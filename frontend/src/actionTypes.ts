export const RULE_ACTION_TYPES: Record<string, string> = {
  stale_firmware: "upgrade_ap_firmware",
  wide_2g_channel: "set_2g_channel_width_20"
};

export function actionTypeForRule(ruleId: string): string | null {
  return RULE_ACTION_TYPES[ruleId] ?? null;
}

export function canProposeAction(recommendation: {
  rule_id: string;
  evidence: Record<string, unknown>;
}): boolean {
  const actionType = actionTypeForRule(recommendation.rule_id);
  if (!actionType) {
    return false;
  }
  if (recommendation.rule_id === "stale_firmware") {
    const evidence = recommendation.evidence;
    const hasTarget = Boolean(evidence.mac);
    const hasLookupHint = Boolean(evidence.platform_code || evidence.model);
    const canAutomate = Boolean(evidence.download_url || evidence.platform_code || evidence.model);
    return hasTarget && hasLookupHint && canAutomate;
  }
  return true;
}
