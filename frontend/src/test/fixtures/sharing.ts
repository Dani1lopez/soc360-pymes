import type {
  InvitationCreateResponse,
  RelationshipListResponse,
  RelationshipResponse,
  SharedProfileItemResponse,
  SupplierProfileResponse,
} from "@/api/schema";

export function makeRelationship(
  overrides: Partial<RelationshipResponse> = {},
): RelationshipResponse {
  return {
    id: "rel-0000-0000-0000-000000000001",
    supplier_tenant_id: "ten-sup-0000-0000-000000000001",
    customer_tenant_id: "ten-cus-0000-0000-000000000001",
    status: "active",
    created_at: "2026-11-15T10:00:00Z",
    activated_at: "2026-11-15T10:05:00Z",
    revoked_at: null,
    revoked_by_tenant_id: null,
    ...overrides,
  };
}

export function makeRelationshipList(
  items: RelationshipResponse[] = [makeRelationship()],
  overrides: Partial<RelationshipListResponse> = {},
): RelationshipListResponse {
  return {
    items,
    total: items.length,
    limit: 20,
    offset: 0,
    ...overrides,
  };
}

export function makeInvitation(
  overrides: Partial<InvitationCreateResponse> = {},
): InvitationCreateResponse {
  return {
    id: "inv-0000-0000-0000-000000000001",
    direction: "as_supplier",
    token: "soc360_inv_one_time_secret_token_9876543210",
    expires_at: "2026-12-09T10:00:00Z",
    created_at: "2026-12-02T10:00:00Z",
    ...overrides,
  };
}

export function makeSharedProfileItem(
  overrides: Partial<SharedProfileItemResponse> = {},
): SharedProfileItemResponse {
  return {
    id: "item-0000-0000-0000-000000000001",
    scope: "email_posture",
    summary: { overall: "protected", domain: "proveedor.es" },
    evidence_id: "evi-0000-0000-0000-000000000001",
    record_hash: "a".repeat(64),
    observed_at: "2026-12-01T09:00:00Z",
    valid_until: "2027-01-01T09:00:00Z",
    updated_at: "2026-12-01T09:00:00Z",
    is_expired: false,
    status_label: "vigente",
    ...overrides,
  };
}

export function makeSupplierProfile(
  overrides: Partial<SupplierProfileResponse> = {},
): SupplierProfileResponse {
  return {
    relationship_id: "rel-0000-0000-0000-000000000001",
    supplier_tenant_id: "ten-sup-0000-0000-000000000001",
    items: [makeSharedProfileItem()],
    ...overrides,
  };
}
