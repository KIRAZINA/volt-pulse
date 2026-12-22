export type AppEnvironmentStatus = 'ok' | 'degraded'

export interface HealthResponse {
  status: AppEnvironmentStatus
  service: string
  version: string
  database: 'ok' | 'unavailable'
}

export type BatteryChemistry = 'auto' | 'lifepo4' | 'agm' | 'gel' | 'li_ion'

export type NominalVoltage = 12 | 24 | 48

export type InverterMode = 'grid' | 'battery' | 'bypass' | 'fault' | 'unknown'

export type SoCMethod =
  | 'ocv_init'
  | 'coulomb'
  | 'full_calibration'
  | 'manual_calibration'

export type EventSeverity = 'info' | 'warning' | 'critical'

export interface Device {
  id: string
  external_device_id: string
  provider: string
  name: string
  model: string | null
  serial_number: string | null
  is_active: boolean
  preferred_locale: string | null
  created_at: string
  updated_at: string
}

export interface DeviceCreate {
  provider: string
  external_device_id: string
  name: string
  model?: string | null
  serial_number?: string | null
  is_active?: boolean
}

export interface DeviceUpdate {
  name?: string
  model?: string | null
  serial_number?: string | null
  is_active?: boolean
  preferred_locale?: string | null
}

export interface ResolvedBatteryProfile {
  chemistry: Exclude<BatteryChemistry, 'auto'>
  nominal_voltage: NominalVoltage
  capacity_ah: number
  full_charge_voltage: number
  cutoff_voltage: number
  charge_efficiency: number
  tail_current_amps: number
  internal_resistance_ohms: number
}

export interface BatteryProfileResponse {
  device_id: string
  chemistry: BatteryChemistry
  nominal_voltage: NominalVoltage | null
  capacity_ah: number | null
  full_charge_voltage: number | null
  cutoff_voltage: number | null
  charge_efficiency: number | null
  tail_current_amps: number | null
  internal_resistance_ohms: number | null
  updated_at: string
  resolved: ResolvedBatteryProfile
  observed_voltage_used: number
  observed_voltage_source: 'latest_telemetry' | 'placeholder'
}

export interface BatteryProfileUpdate {
  chemistry?: BatteryChemistry
  nominal_voltage?: NominalVoltage | null
  capacity_ah?: number | null
  full_charge_voltage?: number | null
  cutoff_voltage?: number | null
  charge_efficiency?: number | null
  tail_current_amps?: number | null
  internal_resistance_ohms?: number | null
}

export interface TelemetrySample {
  id: number
  device_id: string
  timestamp: string
  is_online: boolean
  grid_voltage: number | null
  grid_frequency: number | null
  load_watts: number | null
  load_percent: number | null
  pv_voltage: number | null
  pv_watts: number | null
  battery_voltage: number
  battery_current: number
  battery_power: number | null
  raw_soc: number | null
  temperature: number | null
  mode: InverterMode
  calc_soc: number | null
  soc_method: SoCMethod | null
  raw_payload: Record<string, unknown>
}

export interface LatestTelemetryResponse {
  sample: TelemetrySample
  runtime_hours: number | null
  estimated_charge_minutes?: number | null
}

export interface PollResponse {
  sample: TelemetrySample
  runtime_hours: number | null
  estimated_charge_minutes?: number | null
  events: DeviceEvent[]
}

export interface DeviceEvent {
  id: number
  device_id: string
  event_type: string
  severity: EventSeverity
  message: string
  timestamp: string
  metadata_json: Record<string, unknown> | null
}

export interface TelemetryRecalculationResponse {
  updated_count: number
  latest_calc_soc: number | null
  latest_soc_method: SoCMethod | null
}

export type SoCConfidence = 'high' | 'medium' | 'low'

export interface SoCComparison {
  coulomb_soc: number | null
  energy_wh_soc: number | null
  ocv_compensated_soc: number | null
  raw_inverter_soc: number | null
  spread_percent: number | null
  confidence: SoCConfidence
  hours_since_calibration: number | null
}

export interface BatteryHealthSummary {
  total_discharged_ah: number
  total_charged_ah: number
  efc_cycles: number
  estimated_ir_ohms: number | null
  ir_sample_count: number
  configured_ir_ohms: number
  soh_percent: number | null
  soh_status: 'estimated' | 'insufficient_discharge_data'
  note: string
}

export interface DiagnosticsReport {
  device_id: string
  sample_count: number
  window_start: string | null
  window_end: string | null
  soc_comparison: SoCComparison
  health: BatteryHealthSummary
}

export interface TestNotificationResponse {
  sent: boolean
  channel: string
}

export type TelemetryRangeKey = '1h' | '6h' | '24h' | '7d'

export interface TelemetryHistoryOptions {
  fromTs?: string
  toTs?: string
  limit?: number
}

export type ConsumptionSource =
  | 'measured'
  | 'estimated_battery_power'
  | 'load_percent'
  | 'none'

export type GridState = 'on' | 'off' | 'unknown'

export interface DailyPoint {
  timestamp: string
  grid_voltage: number | null
  grid_present: boolean | null
  grid_state: GridState
  consumption_watts: number | null
  consumption_source: ConsumptionSource
  load_percent: number | null
  mode: string
}

export interface DailySummary {
  uptime_minutes: number
  outage_minutes: number
  outage_count: number
  grid_voltage_min: number | null
  grid_voltage_avg: number | null
  grid_voltage_max: number | null
  peak_consumption_watts: number | null
  avg_consumption_watts: number | null
  peak_load_percent: number | null
  avg_load_percent: number | null
  measured_sample_count: number
  estimated_sample_count: number
  load_percent_sample_count: number
}

export interface DailyReport {
  device_id: string
  day: string
  timezone: string
  window_start: string
  window_end: string
  sample_count: number
  points: DailyPoint[]
  summary: DailySummary
}

export interface DailyChartNotificationResponse {
  sent: boolean
  channel: string
  day: string
  mode: 'photo' | 'text_fallback'
}
