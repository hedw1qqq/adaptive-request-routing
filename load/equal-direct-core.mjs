// Auxiliary direct calibration only. No routing policy or private server input.
export function validateEqualTargets(value) {
  if (!value || Object.keys(value).sort().join(',') !== 'kind,targets' || value.kind !== 'four_equal_direct_targets' ||
      !Array.isArray(value.targets) || value.targets.length !== 4) throw new Error('invalid equal direct targets');
  return Object.freeze(value.targets.map((row, i) => {
    const replica = `replica-${i + 1}`;
    if (!row || Object.keys(row).sort().join(',') !== 'endpoint,replica_id' || row.replica_id !== replica ||
        row.endpoint !== `http://${replica}:8080/v1/work`) throw new Error('invalid direct target identity');
    return Object.freeze({ replica_id: replica, endpoint: row.endpoint });
  }));
}

export function equalTarget(targets, workIndex) {
  if (!Number.isSafeInteger(workIndex) || workIndex < 0) throw new Error('invalid direct work index');
  return targets[workIndex % 4];
}
