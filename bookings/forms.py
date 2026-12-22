import datetime as dt

from django import forms
from django.utils import timezone

from listings.forms import MultipleImageField

from .models import TimeSlot


class BookingForm(forms.Form):
    slot = forms.ModelChoiceField(queryset=TimeSlot.objects.none(), widget=forms.RadioSelect,
                                  error_messages={"required": "Choose one of the free slots."})
    address = forms.CharField(label="Address of the job", max_length=255,
                              widget=forms.TextInput(attrs={"placeholder": "Street, number, floor, city"}))
    problem = forms.CharField(label="Describe the problem", widget=forms.Textarea(attrs={
        "rows": 5, "placeholder": "What needs doing? Since when? Anything the handyman should bring?"}))
    photos = MultipleImageField(label="Photos (optional)")

    def __init__(self, free_slots, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.free_slots = free_slots
        self.fields["slot"].queryset = TimeSlot.objects.filter(pk__in=[s.pk for s in free_slots])

    def clean_photos(self):
        photos = self.cleaned_data.get("photos") or []
        if len(photos) > 5:
            raise forms.ValidationError("You can attach up to 5 photos.")
        return photos

    def slots_by_day(self):
        days = {}
        for s in self.free_slots:
            days.setdefault(s.date, []).append(s)
        return sorted(days.items())


class ReasonForm(forms.Form):
    reason = forms.CharField(label="Reason", widget=forms.Textarea(attrs={"rows": 3}), max_length=500)


class CompleteForm(forms.Form):
    final_price = forms.DecimalField(label="Final price agreed with the client (TND)", min_value=0,
                                     max_digits=8, decimal_places=2)


WEEKDAYS = [(0, "Mon"), (1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri"), (5, "Sat"), (6, "Sun")]


class SlotGeneratorForm(forms.Form):
    """Working days and hours → slots in the single calendar."""

    date_from = forms.DateField(label="From", widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(label="To", widget=forms.DateInput(attrs={"type": "date"}))
    weekdays = forms.TypedMultipleChoiceField(label="Working days", choices=WEEKDAYS, coerce=int,
                                              widget=forms.CheckboxSelectMultiple, initial=[0, 1, 2, 3, 4, 5])
    start = forms.TimeField(label="Day starts at", initial=dt.time(8, 0),
                            widget=forms.TimeInput(attrs={"type": "time"}))
    end = forms.TimeField(label="Day ends at", initial=dt.time(17, 0), widget=forms.TimeInput(attrs={"type": "time"}))
    length = forms.TypedChoiceField(label="Length of a slot", coerce=int, initial=2,
                                    choices=[(1, "1 hour"), (2, "2 hours"), (3, "3 hours"), (4, "4 hours")])

    def clean(self):
        d = super().clean()
        a, b = d.get("date_from"), d.get("date_to")
        if a and b:
            if a < timezone.localdate():
                self.add_error("date_from", "Start from today or later.")
            if b < a:
                self.add_error("date_to", "The end date comes before the start date.")
            elif (b - a).days > 62:
                self.add_error("date_to", "Plan at most two months at a time.")
        if d.get("start") and d.get("end") and d["start"] >= d["end"]:
            self.add_error("end", "The day must end after it starts.")
        return d


class DayOffForm(forms.Form):
    date = forms.DateField(label="Day off", widget=forms.DateInput(attrs={"type": "date"}))
