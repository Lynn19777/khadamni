from django import forms
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _, gettext_lazy, gettext_noop

from core.decorators import signed_in

from .models import Report


class ReportForm(forms.Form):
    # The English reason is stored (the back-office translates it when it shows it)
    REASONS = [gettext_noop("Fake or misleading"), gettext_noop("Insulting or inappropriate"),
               gettext_noop("Spam or advertising"), gettext_noop("Asks to pay outside the agreed price"),
               gettext_noop("Something else")]
    kind = forms.ChoiceField(label=gettext_lazy("What is wrong?"), choices=[(r, gettext_lazy(r)) for r in REASONS],
                             widget=forms.RadioSelect)
    details = forms.CharField(label=gettext_lazy("Details"), required=False,
                              widget=forms.Textarea(attrs={"rows": 4}), max_length=1000)


@signed_in(gettext_lazy("Sign in to report content."))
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
        messages.info(request, _("You can't report your own content."))
        return redirect(request.GET.get("next") or "core:home")
    if target_type == "message" and not target.conversation.has_member(request.user):
        raise Http404
    form = ReportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        reason = form.cleaned_data["kind"]
        if form.cleaned_data["details"]:
            reason += f": {form.cleaned_data['details']}"
        Report.objects.create(reporter=request.user, target_type=target_type, target_id=target_id, reason=reason)
        messages.success(request, _("Thank you. An administrator will look at your report."))
        nxt = request.POST.get("next") or "core:home"
        return redirect(nxt if nxt.startswith("/") else "core:home")
    return render(request, "moderation/report.html", {"form": form, "target": target, "target_type": target_type,
                                                      "target_label": Report.Target(target_type).label,
                                                      "next": request.GET.get("next", "")})
