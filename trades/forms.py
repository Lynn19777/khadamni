from pathlib import Path

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import ProofDocument, Qualification, Trade

ALLOWED_PROOF = {".pdf", ".jpg", ".jpeg", ".png", ".webp"}
MAX_PROOF_MB = 5


class DeclareTradeForm(forms.Form):
    trade = forms.ModelChoiceField(label=_("Trade"), queryset=Trade.objects.none(), empty_label=_("Choose a trade…"))
    years_of_experience = forms.IntegerField(label=_("Years of experience"), min_value=0, max_value=60)

    def __init__(self, handyman, *args, **kwargs):
        super().__init__(*args, **kwargs)
        taken = Qualification.objects.filter(handyman=handyman).values("trade")
        self.fields["trade"].queryset = Trade.objects.filter(active=True).exclude(pk__in=taken)


class VerificationRequestForm(forms.Form):
    """Up to three proofs; at least one is required."""

    ROWS = 3

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for i in range(self.ROWS):
            self.fields[f"type_{i}"] = forms.ChoiceField(
                label=_("Kind of proof"), required=False,
                choices=[("", _("Choose…"))] + list(ProofDocument.ProofType.choices))
            self.fields[f"file_{i}"] = forms.FileField(label=_("File"), required=False)

    def rows(self):
        return [(self[f"type_{i}"], self[f"file_{i}"]) for i in range(self.ROWS)]

    def clean(self):
        data = super().clean()
        self.proofs = []
        for i in range(self.ROWS):
            kind, f = data.get(f"type_{i}"), data.get(f"file_{i}")
            if f and not kind:
                self.add_error(f"type_{i}", _("Say what kind of proof this file is."))
            elif kind and not f:
                self.add_error(f"file_{i}", _("Attach the file."))
            elif f:
                if Path(f.name).suffix.lower() not in ALLOWED_PROOF:
                    self.add_error(f"file_{i}", _("Send a PDF or a picture (JPG, PNG, WEBP)."))
                elif f.size > MAX_PROOF_MB * 1024 * 1024:
                    self.add_error(f"file_{i}", _("The file is larger than %(n)d MB.") % {"n": MAX_PROOF_MB})
                else:
                    self.proofs.append((kind, f))
        if not self.errors and not self.proofs:
            raise forms.ValidationError(_("Attach at least one proof: a diploma, a licence or a portfolio."))
        return data
