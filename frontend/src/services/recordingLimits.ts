export const MAX_RECORDING_SECONDS = 30

export function hasReachedRecordingLimit(seconds: number): boolean {
  return seconds >= MAX_RECORDING_SECONDS
}
