import assert from 'node:assert/strict'
import { test } from 'node:test'
import { hasReachedRecordingLimit, MAX_RECORDING_SECONDS } from '../src/services/recordingLimits.ts'

test('recording limit stops at exactly 30 seconds', () => {
  assert.equal(MAX_RECORDING_SECONDS, 30)
  assert.equal(hasReachedRecordingLimit(29), false)
  assert.equal(hasReachedRecordingLimit(30), true)
  assert.equal(hasReachedRecordingLimit(31), true)
})
