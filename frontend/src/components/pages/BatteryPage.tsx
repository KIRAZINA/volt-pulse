import type {
  BatteryProfileResponse,
  TelemetryRecalculationResponse,
} from '../../api/types'
import { DiagnosticsPanel } from '../DiagnosticsPanel'
import { ProfileSummary } from '../ProfileSummary'

interface BatteryPageProps {
  deviceId: string | null
  profile: BatteryProfileResponse | null
  profileLoading: boolean
  profileError: string | null
  currentSoc: number | null
  onRetryProfile: () => void
  onOpenProfile: () => void
  onCalibrate: (socPercent: number, note?: string) => Promise<void>
  onRecalculate: () => Promise<TelemetryRecalculationResponse>
  diagnosticsRefreshToken: number
}

export function BatteryPage({
  deviceId,
  profile,
  profileLoading,
  profileError,
  currentSoc,
  onRetryProfile,
  onOpenProfile,
  onCalibrate,
  onRecalculate,
  diagnosticsRefreshToken,
}: BatteryPageProps) {
  return (
    <div className="battery-page">
      <ProfileSummary
        profile={profile}
        loading={profileLoading}
        error={profileError}
        currentSoc={currentSoc}
        onRetry={onRetryProfile}
        onEdit={onOpenProfile}
        onCalibrate={onCalibrate}
        onRecalculate={onRecalculate}
      />
      {deviceId ? (
        <DiagnosticsPanel deviceId={deviceId} refreshToken={diagnosticsRefreshToken} />
      ) : null}
    </div>
  )
}
