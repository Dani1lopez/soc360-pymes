import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  NOTIFICATIONS_PAGE_SIZE,
  getUnreadCount,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "../api/notifications-api";

export const notificationsKeys = {
  all: ["notifications"] as const,
  list: (unreadOnly: boolean, offset: number) =>
    ["notifications", "list", unreadOnly, offset] as const,
  unreadCount: ["notifications", "unread-count"] as const,
};

export function useUnreadNotificationsCount() {
  return useQuery({
    queryKey: notificationsKeys.unreadCount,
    queryFn: getUnreadCount,
    refetchInterval: 60_000,
  });
}

export function useNotificationsList(unreadOnly: boolean, offset: number) {
  return useQuery({
    queryKey: notificationsKeys.list(unreadOnly, offset),
    queryFn: () => listNotifications({ unreadOnly, offset, limit: NOTIFICATIONS_PAGE_SIZE }),
  });
}

export function useMarkNotificationRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => markNotificationRead(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: notificationsKeys.all });
    },
  });
}

export function useMarkAllNotificationsRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: markAllNotificationsRead,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: notificationsKeys.all });
    },
  });
}
