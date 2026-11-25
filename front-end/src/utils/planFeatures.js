import { useAuthStore } from '../store';

// On/off features of a plan, as subscription-service names them (package_features). The app asks for the
// feature, not the plan name, so moving a feature to another plan needs no change here.
export const PLAN_FEATURE = {
  CUSTOM_TEMPLATE: 'ALLOW_CUSTOM_TEMPLATE',
};

// Why a feature is locked, shown when the pointer rests on the locked control.
export const PLAN_LOCK_REASON = {
  [PLAN_FEATURE.CUSTOM_TEMPLATE]: 'Tải mẫu PowerPoint riêng chỉ có ở gói Ultra. Bấm để xem các gói.',
};

/**
 * Whether the signed-in user's plan includes `feature`. The plan's features come with the current
 * subscription (SubscriptionSync in App.jsx); until they arrive the control stays usable, and the server
 * still refuses what the plan does not include.
 */
export function usePlanFeature(feature) {
  const value = useAuthStore((state) => state.user?.features?.[feature]);
  return { allowed: value === undefined || value === null || Number(value) > 0, reason: PLAN_LOCK_REASON[feature] };
}
