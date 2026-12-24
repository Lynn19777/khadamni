from django import forms
from django.contrib.auth import password_validation
from django.utils import translation
from django.utils.translation import gettext_lazy as _

from core.constants import ALL_CITIES, GOVERNORATE_CHOICES
from trades.models import Trade

from .models import HandymanProfile, User


def normalise_phone(value):
    digits = "".join(ch for ch in value if ch.isdigit() or ch == "+")
    if digits.startswith("+216"):
        digits = digits[4:]
    if len(digits) != 8 or not digits.isdigit():
        raise forms.ValidationError(_("Enter a Tunisian number with 8 digits, for example 22 345 678."))
    return digits


class SignUpForm(forms.Form):
    role = forms.ChoiceField(label=_("I want to"), choices=[("client", _("Book handymen")), ("handyman", _("Offer my services"))],
                             widget=forms.RadioSelect, initial="client")
    first_name = forms.CharField(label=_("First name"), max_length=60)
    last_name = forms.CharField(label=_("Last name"), max_length=60)
    email = forms.EmailField(label=_("E-mail"))
    phone = forms.CharField(label=_("Phone number"), max_length=20,
                            widget=forms.TextInput(attrs={"placeholder": "22 345 678", "inputmode": "tel"}))
    governorate = forms.ChoiceField(label=_("Governorate"), choices=[("", _("Choose…"))] + GOVERNORATE_CHOICES)
    city = forms.CharField(label=_("City"), max_length=60, widget=forms.TextInput(attrs={"list": "cities"}))
    password1 = forms.CharField(label=_("Password"), widget=forms.PasswordInput, strip=False,
                                help_text=_("At least 8 characters, not only digits."))
    password2 = forms.CharField(label=_("Repeat the password"), widget=forms.PasswordInput, strip=False)
    activation_channel = forms.ChoiceField(label=_("Send my activation code"), choices=User.ActivationChannel.choices,
                                           widget=forms.RadioSelect, initial="email")
    bio = forms.CharField(label=_("A few words about your work"), required=False,
                          widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.trades = sorted(Trade.objects.filter(active=True), key=lambda t: t.display_name)
        self.declared = []
        self.cities = ALL_CITIES

    def trade_rows(self):
        data = self.data if self.is_bound else {}
        return [{"trade": t, "checked": data.get(f"trade_{t.pk}") == "on",
                 "years": data.get(f"years_{t.pk}", "")} for t in self.trades]

    def clean_email(self):
        email = self.cleaned_data["email"].lower().strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(_("An account already uses this e-mail address."))
        return email

    def clean_phone(self):
        phone = normalise_phone(self.cleaned_data["phone"])
        if User.objects.filter(phone=phone).exists():
            raise forms.ValidationError(_("An account already uses this phone number."))
        return phone

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", _("The two passwords don't match."))
        if p1:
            try:
                password_validation.validate_password(
                    p1, User(first_name=data.get("first_name", ""), email=data.get("email", "")))
            except forms.ValidationError as e:
                self.add_error("password1", e)
        if data.get("role") == "handyman":
            for t in self.trades:
                if self.data.get(f"trade_{t.pk}") == "on":
                    try:
                        years = int(self.data.get(f"years_{t.pk}") or 0)
                    except ValueError:
                        years = -1
                    if not 0 <= years <= 60:
                        raise forms.ValidationError(_("Check the years of experience for %(trade)s.") % {"trade": t.display_name})
                    self.declared.append((t, years))
            if not self.declared:
                raise forms.ValidationError(_("A handyman declares at least one trade, with his years of experience."))
        return data

    def save(self):
        from trades.models import Qualification

        d = self.cleaned_data
        user = User(first_name=d["first_name"].strip(), last_name=d["last_name"].strip(), email=d["email"],
                    phone=d["phone"], governorate=d["governorate"], city=d["city"].strip(),
                    role=d["role"], activation_channel=d["activation_channel"],
                    language=translation.get_language() or "")
        user.set_password(d["password1"])
        user.save()
        if user.is_handyman:
            HandymanProfile.objects.create(user=user, bio=d.get("bio", ""))
            for trade, years in self.declared:
                Qualification.objects.create(handyman=user, trade=trade, years_of_experience=years)
        user.sign_up()
        return user


class ActivationForm(forms.Form):
    code = forms.CharField(label=_("Activation code"), max_length=6, min_length=6,
                           widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code",
                                                         "class": "code-input", "placeholder": "••••••"}))


class SignInForm(forms.Form):
    identifier = forms.CharField(label=_("E-mail or phone number"))
    password = forms.CharField(label=_("Password"), widget=forms.PasswordInput, strip=False)
    remember = forms.BooleanField(label=_("Remember me"), required=False,
                                  help_text=_("Stay signed in on this device for 30 days, until you sign out."))


class ProfileForm(forms.ModelForm):
    bio = forms.CharField(label=_("About my work"), required=False, widget=forms.Textarea(attrs={"rows": 4}))

    class Meta:
        model = User
        fields = ["first_name", "last_name", "phone", "governorate", "city"]
        widgets = {"city": forms.TextInput(attrs={"list": "cities"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cities = ALL_CITIES
        if self.instance.is_handyman:
            self.fields["bio"].initial = self.instance.handyman_profile.bio
        else:
            del self.fields["bio"]

    def clean_phone(self):
        phone = normalise_phone(self.cleaned_data["phone"])
        if User.objects.filter(phone=phone).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(_("An account already uses this phone number."))
        return phone

    def save(self, commit=True):
        user = super().save(commit)
        if user.is_handyman and "bio" in self.cleaned_data:
            user.handyman_profile.bio = self.cleaned_data["bio"]
            user.handyman_profile.save(update_fields=["bio"])
        return user


class PasswordResetRequestForm(forms.Form):
    email = forms.EmailField(label=_("E-mail of your account"))


class DeleteAccountForm(forms.Form):
    password = forms.CharField(label=_("Type your password to confirm"), widget=forms.PasswordInput, strip=False)
    confirm = forms.BooleanField(label=_("I understand that my account will be deleted for good."))
