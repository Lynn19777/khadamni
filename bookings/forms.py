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


def date_input():
    # <input type="date"> only accepts ISO dates; the en-GB format (24/12/2026) would leave it empty
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


def time_input():
    return forms.TimeInput(format="%H:%M", attrs={"type": "time"})


WEEKDAYS = [(0, "Mon"), (1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri"), (5, "Sat"), (6, "Sun")]


class SlotGeneratorForm(forms.Form):
    """Working days and hours → slots in the single calendar."""

    date_from = forms.DateField(label="From", widget=date_input())
    date_to = forms.DateField(label="To", widget=date_input())
    weekdays = forms.TypedMultipleChoiceField(label="Working days", choices=WEEKDAYS, coerce=int,
                                              widget=forms.CheckboxSelectMultiple, initial=[0, 1, 2, 3, 4, 5])
    start = forms.TimeField(label="Day starts at", initial=dt.time(8, 0),
                            widget=time_input())
    end = forms.TimeField(label="Day ends at", initial=dt.time(17, 0), widget=time_input())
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


class SingleSlotForm(forms.Form):
    """One slot on one day, at any time and of any length."""

    WEEKS_AHEAD = 8  # same horizon as the week view of the calendar

    date = forms.DateField(label="Day", widget=date_input())
    start = forms.TimeField(label="Starts at", widget=time_input())
    end = forms.TimeField(label="Ends at", widget=time_input())

    def __init__(self, handyman, *args, **kwargs):
        kwargs.setdefault("auto_id", "one_%s")  # the page has other forms with date/start/end fields
        super().__init__(*args, **kwargs)
        self.handyman = handyman

    @classmethod
    def last_day(cls):
        today = timezone.localdate()
        return today - dt.timedelta(days=today.weekday()) + dt.timedelta(weeks=cls.WEEKS_AHEAD, days=6)

    def clean(self):
        d = super().clean()
        day, start, end = d.get("date"), d.get("start"), d.get("end")
        if not (day and start and end):
            return d
        now = timezone.localtime()
        if day < now.date():
            self.add_error("date", "Pick today or a later day.")
        elif day > self.last_day():
            self.add_error("date", f"You can plan up to {self.WEEKS_AHEAD} weeks ahead.")
        elif day == now.date() and start <= now.time():
            self.add_error("start", "This time has already passed today.")
        if start >= end:
            self.add_error("end", "The slot must end after it starts.")
        elif dt.datetime.combine(day, end) - dt.datetime.combine(day, start) < dt.timedelta(minutes=15):
            self.add_error("end", "A slot lasts at least 15 minutes.")
        if not self.errors:
            clash = TimeSlot.objects.overlapping(self.handyman, day, start, end).first()
            if clash:
                raise forms.ValidationError(
                    f"This overlaps your slot {clash.start_time:%H:%M}–{clash.end_time:%H:%M} on that day.")
        return d


class DayOffForm(forms.Form):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("auto_id", "off_%s")
        super().__init__(*args, **kwargs)

    date = forms.DateField(label="Day off", widget=date_input())
