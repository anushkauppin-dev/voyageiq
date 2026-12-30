import { Bookmark, BookOpen, CloudSun, Compass, History, Settings, Ship, ShipWheel } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export interface AppNavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

/** The application sections, in sidebar order. */
export const APP_NAV: AppNavItem[] = [
  { to: '/dashboard', label: 'Dashboard', icon: ShipWheel },
  { to: '/plan', label: 'Route Planner', icon: Compass },
  { to: '/voyage', label: 'Voyage Analysis', icon: Ship },
  { to: '/history', label: 'Voyage History', icon: History },
  { to: '/saved', label: 'Saved Routes', icon: Bookmark },
  { to: '/environment', label: 'Environmental Insights', icon: CloudSun },
  { to: '/settings', label: 'Settings', icon: Settings },
  { to: '/help', label: 'Help & Documentation', icon: BookOpen },
];
