from pathlib import Path

from django import forms
from django.conf import settings

from core.constants import ALL_CITIES, GOVERNORATE_CHOICES
from trades.models import Qualification, Trade

from .models import Listing, PricingUnit

ALLOWED_IMG = {".jpg", ".jpeg", ".png", ".webp"}


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    widget = MultipleFileInput

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        out = []
        for f in files:
            f = super().clean(f, initial)
            if Path(f.name).suffix.lower() not in ALLOWED_IMG:
                raise forms.ValidationError("Pictures must be JPG, PNG or WEBP.")
            if f.size > 5 * 1024 * 1024:
                raise forms.ValidationError(f"“{f.name}” is larger than 5 MB.")
            out.append(f)
        return out


class ListingForm(forms.ModelForm):
    new_photos = MultipleImageField(label="Add pictures")

    class Meta:
        model = Listing
        fields = ["trade", "title", "description", "governorate", "city", "radius_km",
                  "min_price", "max_price", "pricing_unit"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 6, "placeholder": "What you do, what is included, "
                                                 "materials, how long it usually takes…"}),
            "city": forms.TextInput(attrs={"list": "cities"}),
            "min_price": forms.NumberInput(attrs={"step": "1", "min": "0"}),
            "max_price": forms.NumberInput(attrs={"step": "1", "min": "0"}),
            "radius_km": forms.NumberInput(attrs={"min": "1", "max": "200"}),
        }
        labels = {"description": "Work specification"}

    def __init__(self, handyman, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.handyman = handyman
        self.cities = ALL_CITIES
        declared = Qualification.objects.filter(handyman=handyman).values("trade")
        self.fields["trade"].queryset = Trade.objects.filter(pk__in=declared, active=True)
        self.fields["trade"].empty_label = "Choose one of your trades…"
        self.fields["governorate"].choices = [("", "Choose…")] + GOVERNORATE_CHOICES
        if self.instance.pk:
            # The trade of a listing can't be changed after creation
            self.fields["trade"].disabled = True
            self.fields["trade"].queryset = Trade.objects.filter(pk=self.instance.trade_id)
            self.fields["trade"].help_text = "The trade can't be changed after the listing is created."
        else:
            self.fields["governorate"].initial = handyman.governorate
            self.fields["city"].initial = handyman.city

    def clean(self):
        data = super().clean()
        keep = self.instance.photos.count() if self.instance.pk else 0
        removing = len(self.data.getlist("remove_photo")) if hasattr(self.data, "getlist") else 0
        total = keep - removing + len(data.get("new_photos") or [])
        mx = settings.KHADAMNI["MAX_LISTING_PHOTOS"]
        if total > mx:
            self.add_error("new_photos", f"A listing has at most {mx} pictures (you would have {total}).")
        if total < settings.KHADAMNI["MIN_LISTING_PHOTOS"]:
            self.add_error("new_photos", "A listing needs at least one picture.")
        lo, hi = data.get("min_price"), data.get("max_price")
        if lo is not None and hi is not None and lo > hi:
            self.add_error("max_price", "The maximum price must be at least the minimum price.")
        return data


class SearchForm(forms.Form):
    SORTS = [("recent", "Newest"), ("rating", "Best rated"), ("price_asc", "Price: low to high"),
             ("price_desc", "Price: high to low")]
    q = forms.CharField(required=False, label="Keywords")
    trade = forms.ModelChoiceField(queryset=Trade.objects.filter(active=True), required=False,
                                   empty_label="All trades")
    governorate = forms.ChoiceField(choices=[("", "All of Tunisia")] + GOVERNORATE_CHOICES, required=False)
    city = forms.CharField(required=False, widget=forms.TextInput(attrs={"list": "cities", "placeholder": "Any city"}))
    min_price = forms.DecimalField(required=False, min_value=0, widget=forms.NumberInput(attrs={"placeholder": "min"}))
    max_price = forms.DecimalField(required=False, min_value=0, widget=forms.NumberInput(attrs={"placeholder": "max"}))
    pricing_unit = forms.ChoiceField(choices=[("", "Any unit")] + list(PricingUnit.choices), required=False)
    rating = forms.ChoiceField(choices=[("", "Any rating"), ("4", "4 ★ and more"), ("3", "3 ★ and more")],
                               required=False)
    verified = forms.BooleanField(required=False, label="Verified handymen only")
    sort = forms.ChoiceField(choices=SORTS, required=False)
