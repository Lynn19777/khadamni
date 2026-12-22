from django import forms


class ReviewForm(forms.Form):
    rating = forms.TypedChoiceField(label="Your rating", coerce=int, widget=forms.RadioSelect,
                                    choices=[(i, f"{i}") for i in range(5, 0, -1)])
    comment = forms.CharField(label="Your comment", widget=forms.Textarea(attrs={
        "rows": 4, "placeholder": "How did it go? Was the work clean, on time, at the agreed price?"}), max_length=1500)


class ReplyForm(forms.Form):
    reply = forms.CharField(label="Your reply", widget=forms.Textarea(attrs={"rows": 3}), max_length=1000)
