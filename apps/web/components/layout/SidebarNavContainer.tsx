"use client";
import { useMemo } from "react";
import { usePathname } from "next/navigation";
import {
  CalendarDays,
  ChartGantt,
  Kanban,
  Target,
  Users,
  Settings,
  Bell,
  History,
  ClipboardList,
  Workflow,
  MessageCircle,
  LifeBuoy,
  Search,
  TrendingUp,
  ListChecks,
  Inbox,
  FileText,
  FolderOpen,
  Calculator,
  Map as MapIcon,
} from "lucide-react";
import { Kbd } from "@/components/ui/Kbd";
import { useNotificationsBadge } from "@/lib/hooks/use-notifications";
import { useIncomingBadge } from "@/lib/hooks/use-incoming";
import { useMe } from "@/lib/hooks/use-me";
import { SidebarNav, type NavItem } from "./SidebarNav";

interface SidebarNavContainerProps {
  onNotificationsClick: () => void;
  onSearchClick: () => void;
}

// Owns the polling hooks (notifications badge, /me).
// Sits between AppShell and SidebarNav so that 30s polling re-renders
// stop here instead of cascading through AppShell's drawer/search/content.
export function SidebarNavContainer({
  onNotificationsClick,
  onSearchClick,
}: SidebarNavContainerProps) {
  const pathname = usePathname();
  const { data: badge } = useNotificationsBadge();
  const { data: incomingBadge } = useIncomingBadge();
  const { data: me } = useMe();

  const unreadCount = badge?.unread ?? 0;
  const incomingCount = incomingBadge?.new ?? 0;
  const isAdmin = me?.role === "admin";
  const isAdminOrHead = me?.role === "admin" || me?.role === "head";

  const canAccessPool = isAdminOrHead || (me?.role === "manager" && !!me.can_access_lead_pool);

  // Items list. Order matches what the sidebar renders top-to-bottom;
  // gating by role happens at build time so the active-route lookup
  // can't accidentally match a hidden row.
  const items: NavItem[] = useMemo(() => {
    const base: NavItem[] = [
      {
        id: "search",
        label: "Поиск",
        icon: <Search size={18} />,
        ariaLabel: "Открыть глобальный поиск (⌘K)",
        onClick: onSearchClick,
        trailing: <Kbd>⌘K</Kbd>,
      },
      { id: "today",      label: "Сегодня",   href: "/today",      icon: <CalendarDays size={18} /> },
      { id: "tasks",      label: "Задачи",    href: "/tasks",      icon: <ListChecks size={18} /> },
      { id: "forecast",   label: "Прогноз",   href: "/forecast",   icon: <TrendingUp size={18} /> },
      { id: "pipeline",   label: "Воронка",   href: "/pipeline",   icon: <Kanban size={18} /> },
      { id: "projects",   label: "Проекты",   href: "/projects",   icon: <ChartGantt size={18} /> },
      {
        id: "incoming",
        label: "Входящие",
        href: "/incoming",
        icon: <Inbox size={18} />,
        badge: incomingCount,
        ariaLabel: `Входящие заявки${incomingCount > 0 ? ` (${incomingCount} новых)` : ""}`,
      },
      { id: "triage",     label: "Мессенджеры", href: "/triage",    icon: <MessageCircle size={18} /> },
      // КП и матрица — готовые HTML-страницы во фрейме (app/(app)/kp, app/(app)/dealer-matrix).
      { id: "kp",         label: "КП",        href: "/kp",         icon: <FileText size={18} /> },
      { id: "dealer-matrix", label: "Дилерская матрица", href: "/dealer-matrix", icon: <Calculator size={18} /> },
      { id: "map",       label: "Карта",     href: "/map",        icon: <MapIcon size={18} /> },
    ];
    if (canAccessPool) {
      base.push({ id: "leads-pool", label: "База лидов", href: "/leads-pool", icon: <Target size={18} /> });
    }
    if (isAdminOrHead) {
      base.push({ id: "client-folders", label: "Папки клиентов", href: "/client-folders", icon: <FolderOpen size={18} /> });
      base.push({ id: "forms",       label: "Формы",         href: "/forms",       icon: <ClipboardList size={18} /> });
      base.push({ id: "automations", label: "Автоматизации", href: "/automations", icon: <Workflow size={18} /> });
    }
    base.push({
      id: "team",
      label: "Команда",
      href: isAdminOrHead ? "/team" : "/settings?section=team",
      icon: <Users size={18} />,
    });
    base.push({ id: "guide", label: "Руководство", href: "/guide", icon: <LifeBuoy size={18} /> });
    if (isAdmin) {
      base.push({ id: "audit", label: "Журнал", href: "/audit", icon: <History size={18} /> });
    }
    base.push({
      id: "notifications",
      label: "Уведомления",
      icon: <Bell size={18} />,
      badge: unreadCount,
      ariaLabel: `Уведомления${unreadCount > 0 ? ` (${unreadCount} непрочитанных)` : ""}`,
      onClick: onNotificationsClick,
    });
    base.push({ id: "settings", label: "Настройки", href: "/settings", icon: <Settings size={18} /> });
    return base;
  }, [isAdmin, isAdminOrHead, canAccessPool, unreadCount, incomingCount, onNotificationsClick, onSearchClick]);

  // The active item is whichever route currently matches. Notifications
  // (no href) can never be "active" — only highlighted on hover.
  const activeId = useMemo(() => {
    const match = items.find(
      (it) =>
        it.href && (pathname === it.href || pathname.startsWith(it.href + "/")),
    );
    return match?.id ?? null;
  }, [items, pathname]);

  return <SidebarNav items={items} activeId={activeId} />;
}
