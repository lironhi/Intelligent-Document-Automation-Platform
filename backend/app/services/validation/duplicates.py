"""Business-identity keys for duplicate detection.

A document's identity is supplier + document type + document number. The supplier is identified
by tax ID when available and by normalised name as a second key, so the same document is caught
even if one extraction missed the tax ID. Without a document number there is no business key:
we would rather miss a duplicate than block a legitimate document (hash duplicates still apply).
"""

from __future__ import annotations

from app.core.text import normalize_company_name, normalize_identifier


def business_keys(
    *, supplier_tax_id: str | None, supplier_name: str | None, document_type: str | None, document_number: str | None
) -> set[str]:
    number = normalize_identifier(document_number)
    if not number or not document_type:
        return set()
    keys: set[str] = set()
    tax_id = normalize_identifier(supplier_tax_id)
    if len(tax_id) >= 5:
        keys.add(f"tax:{tax_id}|{document_type}|{number}")
    name = normalize_company_name(supplier_name)
    if name:
        keys.add(f"name:{name}|{document_type}|{number}")
    return keys
