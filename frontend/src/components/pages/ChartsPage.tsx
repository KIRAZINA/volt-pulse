import type {
  DailyReport,
  TelemetryRangeKey,
  TelemetrySample,
} from '../../api/types'
import { DailyCharts } from '../DailyCharts'
import { TelemetryCharts } from '../TelemetryCharts'

export interface ChartsPageProps {
  history: TelemetrySample[]
  historyError: string | null
  latest: TelemetrySample | null
  runtimeHours: number | null
  onRetry: () => void
  range: TelemetryRangeKey
  onRangeChange: (range: TelemetryRangeKey) => void
  onExportCsv: () => Promise<void>
  exporting: boolean
  exportError: string | null
  dailyReport: DailyReport | null
  dailyLoading: boolean
  dailyError: string | null
  dailyDate: string
  onDailyDateChange: (date: string) => void
  onSendDailyCharts: () => Promise<void>
  sendingDaily: boolean
  dailySendMessage: string | null
  dailySendError: string | null
}

export default function ChartsPage({
  history,
  historyError,
  latest,
  runtimeHours,
  onRetry,
  range,
  onRangeChange,
  onExportCsv,
  exporting,
  exportError,
  dailyReport,
  dailyLoading,
  dailyError,
  dailyDate,
  onDailyDateChange,
  onSendDailyCharts,
  sendingDaily,
  dailySendMessage,
  dailySendError,
}: ChartsPageProps) {
  return (
    <div className="charts-page">
      <TelemetryCharts
        history={history}
        historyError={historyError}
        latest={latest}
        runtimeHours={runtimeHours}
        onRetry={onRetry}
        range={range}
        onRangeChange={onRangeChange}
        onExportCsv={onExportCsv}
        exporting={exporting}
        exportError={exportError}
      />
      <DailyCharts
        report={dailyReport}
        loading={dailyLoading}
        error={dailyError}
        date={dailyDate}
        onDateChange={onDailyDateChange}
        onSendTelegram={onSendDailyCharts}
        sending={sendingDaily}
        sendMessage={dailySendMessage}
        sendError={dailySendError}
      />
    </div>
  )
}
