from django.contrib import admin

from .models import ProofDocument, Qualification, Trade, VerificationRequest

admin.site.register(Trade)
admin.site.register(Qualification)
admin.site.register(VerificationRequest)
admin.site.register(ProofDocument)
