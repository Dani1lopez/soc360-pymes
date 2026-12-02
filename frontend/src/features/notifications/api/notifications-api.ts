import { apiFetch } from "@/api/client";
import type {
  MarkAllReadResponse,
  NotificationListResponse,
  NotificationResponse,
  UnreadCountResponse,
} from "@/api/schema";

const BASE = "/api/v1/notifications";

export const NOTIFICATIONS_PAGE_SIZE = 20;

export function listNotifications({
  unreadOnly = false,
  offset = 0,
  limit = NOTIFICATIONS_PAGE_SIZE,
}: {
  unreadOnly?: boolean;
  offset?: number;
  limit?: number;
} = {}): Promise<NotificationListResponse> {
  const query = new URLSearchParams({
    unread_only: String(unreadOnly),
    offset: String(offset),
    limit: String(limit),
  });
  return apiFetch<NotificationListResponse>(`${BASE}?${query.toString()}`);
}

export function getUnreadCount(): Promise<UnreadCountResponse> {
  return apiFetch<UnreadCountResponse>(`${BASE}/unread-count`);
}

export function markNotificationRead(id: string): Promise<NotificationResponse> {
  return apiFetch<NotificationResponse>(`${BASE}/${encodeURIComponent(id)}/read`, {
    method: "POST",
  });
}

export function markAllNotificationsRead(): Promise<MarkAllReadResponse> {
  return apiFetch<MarkAllReadResponse>(`${BASE}/read-all`, {
    method: "POST",
  });
}
