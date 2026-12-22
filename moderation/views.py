from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render

from core.decorators import signed_in

from .models import Report


class ReportForm(forms.Form):
    REASONS = ["Fake or misleading", "Insulting or inappropriate", "Spam or advertising", "Asks to pay outside "
               "the agreed price", "Something else"]
    kind = forms.ChoiceField(label="What is wrong?", choices=[(r, r) for r in REASONS], widget=forms.RadioSelect)
    details = forms.CharField(label="Details", required=False, widget=forms.Textarea(attrs={"rows": 4}),
                              max_length=1000)


@signed_in("Sign in to report content.")
def report(request, target_type, target_id):
    """Report content: a listing, a user, a message or a review."""
    if target_type not in Report.Target.values:
        raise Http404
    probe = Report(target_type=target_type, target_id=target_id)
    target = probe.target
    if target is None:
        raise Http404
    owner = probe.target_owner
    if owner and owner.pk == request.user.pk:
        messages.info(request, "You can't report your own content.")
        return redirect(request.GET.get("next") or "core:home")
    if target_type == "message" and not target.conversation.has_member(request.user):
        raise Http404
    form = ReportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        reason = form.cleaned_data["kind"]
        if form.cleaned_data["details"]:
            reason += f" — {form.cleaned_data['details']}"
        Report.objects.create(reporter=request.user, target_type=target_type, target_id=target_id, reason=reason)
        messages.success(request, "Thank you. An administrator will look at your report.")
        nxt = request.POST.get("next") or "core:home"
        return redirect(nxt if nxt.startswith("/") else "core:home")
    return render(request, "moderation/report.html", {"form": form, "target": target, "target_type": target_type,
                                                      "next": request.GET.get("next", "")})
