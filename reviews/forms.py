from django import forms
from django.utils.translation import gettext_lazy as _


class ReviewForm(forms.Form):
    rating = forms.TypedChoiceField(label=_("Your rating"), coerce=int, widget=forms.RadioSelect,
                                    choices=[(i, f"{i}") for i in range(5, 0, -1)])
    comment = forms.CharField(label=_("Your comment"), widget=forms.Textarea(attrs={
        "rows": 4, "placeholder": _("How did it go? Was the work clean, on time, at the agreed price?")}), max_length=1500)


class ReplyForm(forms.Form):
    reply = forms.CharField(label=_("Your reply"), widget=forms.Textarea(attrs={"rows": 3}), max_length=1000)
