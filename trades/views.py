import mimetypes

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from core.decorators import handyman_required, signed_in

from .forms import DeclareTradeForm, VerificationRequestForm
from .models import ProofDocument, Qualification, VerificationRequest


@handyman_required
def my_trades(request):
    quals = (Qualification.objects.filter(handyman=request.user).select_related("trade")
             .prefetch_related("verification_requests__documents"))
    form = DeclareTradeForm(request.user)
    return render(request, "trades/my_trades.html", {"qualifications": quals, "form": form})


@handyman_required
def declare_trade(request):
    """Declare a trade (use case « Declare a trade »)."""
    form = DeclareTradeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        q = Qualification.objects.create(handyman=request.user, trade=form.cleaned_data["trade"],
                                         years_of_experience=form.cleaned_data["years_of_experience"])
        messages.success(request, _("“%(trade)s” is added to your trades. Send a proof to get it verified.")
                         % {"trade": q.trade.display_name})
        return redirect("trades:request_verification", q.pk)
    if request.method == "POST":
        messages.error(request, _("Choose a trade and your years of experience."))
    return redirect("trades:my_trades")


@handyman_required
def request_verification(request, pk):
    """Request trade verification «include» Upload proof documents."""
    q = get_object_or_404(Qualification, pk=pk, handyman=request.user)
    if not q.can_request_verification:
        messages.info(request, _("This trade is already verified or being checked."))
        return redirect("trades:my_trades")
    form = VerificationRequestForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            vr = VerificationRequest.objects.create(qualification=q)
            for kind, f in form.proofs:
                ProofDocument.objects.create(request=vr, type=kind, file=f, original_name=f.name[:200])
            q.verification_status = Qualification.VerificationStatus.PENDING
            q.save(update_fields=["verification_status"])
        messages.success(request, _("Your request is sent. An administrator will check your proof."))
        return redirect("trades:my_trades")
    return render(request, "trades/request_verification.html", {"q": q, "form": form,
                                                                 "previous": q.verification_requests.all()})


@signed_in()
def proof_file(request, pk):
    """Proofs are only visible to their handyman and to administrators."""
    doc = get_object_or_404(ProofDocument.objects.select_related("request__qualification"), pk=pk)
    if not (request.user.is_admin or request.user.pk == doc.request.qualification.handyman_id):
        raise PermissionDenied
    ctype = mimetypes.guess_type(doc.file.name)[0] or "application/octet-stream"
    resp = FileResponse(doc.file.open("rb"), content_type=ctype)
    resp["Content-Disposition"] = f'inline; filename="{doc.original_name or "proof"}"'
    resp["Cache-Control"] = "private, no-store"
    return resp
