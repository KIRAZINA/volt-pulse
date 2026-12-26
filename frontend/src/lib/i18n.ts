/**
 * Lightweight, strictly typed localization for volt-pulse.
 *
 * English is the source of truth: `MessageKey` is derived from the `en`
 * dictionary, and the `uk` dictionary is typed `Record<MessageKey, string>`, so
 * a missing Ukrainian key is a compile error.
 */

export type Locale = 'en' | 'uk'

export const LOCALE_STORAGE_KEY = 'volt-pulse.locale'
export const SUPPORTED_LOCALES: readonly Locale[] = ['en', 'uk']

const en = {
  // ---- error boundary ---------------------------------------------------
  'errorBoundary.title': 'Charts failed to load',
  'errorBoundary.message':
    'The chart bundle could not be displayed. The rest of the dashboard is still available — retry loading the charts.',
  'errorBoundary.retry': 'Retry charts',

  // ---- common -----------------------------------------------------------
  'common.retry': 'Retry',
  'common.cancel': 'Cancel',
  'common.close': 'Close',
  'common.optional': 'optional',
  'common.dismiss': 'Dismiss',

  // ---- units and format labels ------------------------------------------
  'unit.v': 'V',
  'unit.a': 'A',
  'unit.w': 'W',
  'unit.hz': 'Hz',
  'unit.ah': 'Ah',
  'unit.ohm': 'Ω',
  'unit.hourShort': 'h',
  'unit.minuteShort': 'm',
  'mode.grid': 'GRID',
  'mode.battery': 'BATTERY',
  'mode.bypass': 'BYPASS',
  'mode.fault': 'FAULT',
  'mode.unknown': 'UNKNOWN',
  'socMethod.ocv_init': 'OCV Init',
  'socMethod.coulomb': 'Coulomb',
  'socMethod.full_calibration': 'Full Calibration',
  'socMethod.manual_calibration': 'Manual Calibration',
  'socMethod.unknown': 'Unknown',
  'chemistry.auto': 'Auto-detect',
  'chemistry.lifepo4': 'LiFePO4',
  'chemistry.agm': 'AGM',
  'chemistry.gel': 'Gel',
  'chemistry.li_ion': 'Li-ion',
  'eventType.grid_lost': 'Grid Lost',
  'eventType.grid_restored': 'Grid Restored',
  'eventType.soc_calibrated': 'SoC Calibrated',
  'eventType.low_battery': 'Low Battery',
  'eventType.battery_low': 'Low Battery',
  'eventType.battery_critical': 'Critical Battery',
  'eventType.telemetry_stale': 'Telemetry Stale',
  'eventType.telemetry_recovered': 'Telemetry Recovered',
  'eventType.high_discharge': 'High Discharge',
  'eventMessage.grid_lost': 'Grid power lost; inverter switched to battery mode.',
  'eventMessage.grid_restored': 'Grid power restored; inverter left battery mode.',
  'eventMessage.low_battery': 'Battery state of charge is low.',
  'eventMessage.low_battery.detail':
    'Battery state of charge {soc}% is at or below the {threshold}% threshold.',
  'eventMessage.battery_critical': 'Battery state of charge is critically low.',
  'eventMessage.soc_calibrated': 'Battery state of charge calibrated.',
  'eventMessage.soc_calibrated.full':
    'Battery state of charge calibrated to {soc}% at full charge.',
  'eventMessage.soc_calibrated.manual':
    'Battery state of charge manually calibrated to {soc}%.',
  'eventMessage.soc_calibrated.withNote': '{message} Note: {note}',
  'eventMessage.telemetry_stale': 'No telemetry received from the device.',
  'eventMessage.telemetry_stale.detail':
    'No telemetry received from the device for {minutes} min.',
  'eventMessage.telemetry_recovered': 'Telemetry has resumed.',
  'eventMessage.high_discharge': 'High battery discharge current detected.',
  'eventMessage.high_discharge.detail':
    'High battery discharge: {amps} A sustained for {seconds} s.',
  'severity.info': 'Info',
  'severity.warning': 'Warning',
  'severity.critical': 'Critical',

  // ---- sidebar and pages ------------------------------------------------
  'sidebar.nav.aria': 'Primary navigation',
  'sidebar.brand': 'Volt Pulse',
  'sidebar.nav.overview': 'Overview',
  'sidebar.nav.charts': 'Charts',
  'sidebar.nav.battery': 'Battery & Health',
  'sidebar.nav.settings': 'Settings',
  'sidebar.collapse': 'Collapse sidebar',
  'sidebar.expand': 'Expand sidebar',
  'sidebar.close': 'Close navigation menu',
  'sidebar.version': 'v{version}',
  'page.overview.title': 'Overview',
  'page.overview.description':
    'Live battery state, home consumption, and power status at a glance.',
  'page.charts.title': 'Charts',
  'page.charts.description':
    'SoC history, battery power signals, and daily consumption and grid charts.',
  'page.battery.title': 'Battery & Health',
  'page.battery.description':
    'Battery profile, calibration controls, and derived health diagnostics.',
  'page.settings.title': 'Settings',
  'page.settings.description':
    'Devices, interface preferences, notifications, and security.',

  // ---- header -----------------------------------------------------------
  'header.subtitle': 'Inverter telemetry console',
  'header.openMenu': 'Open navigation menu',
  'header.backend.ok': 'Backend ok',
  'header.backend.checking': 'Backend checking',
  'header.backend.error': 'Backend error',
  'header.backend.title': 'FastAPI backend readiness',
  'header.autoRefresh': 'Auto-refresh',
  'header.autoRefresh.title': 'Reload dashboard data every 15 seconds',
  'header.autoRefresh.interval': '15s',
  'header.device': 'Device',
  'header.noDevices': 'No devices registered',
  'header.inactiveSuffix': ' (inactive)',
  'header.addDevice': 'Add Device',
  'header.pollNow': 'Poll Now',
  'header.polling': 'Polling…',
  'header.batteryProfile': 'Battery Profile',
  'header.delete': 'Delete',
  'header.logout': 'Log out / Clear token',
  'header.logout.title': 'Remove the saved API token from this browser',
  'header.menu': 'Menu',
  'header.menu.title': 'More actions',
  'header.language': 'Language',
  'header.language.uk': 'UK',
  'header.language.en': 'EN',
  'header.language.title': 'Switch interface language',

  // ---- delete confirmation ---------------------------------------------
  'delete.title': 'Delete “{name}”?',
  'delete.body':
    'This permanently removes the device, battery profile, telemetry history, and events.',
  'delete.confirm': 'Confirm delete',
  'delete.deleting': 'Deleting…',

  // ---- device meta strip ------------------------------------------------
  'meta.externalId': 'External ID',
  'meta.model': 'Model',
  'meta.serial': 'Serial',
  'meta.active': 'Active',
  'meta.paused': 'Polling paused',

  // ---- KPI cards --------------------------------------------------------
  'kpi.calculatedSoc': 'Calculated SoC',
  'kpi.calculatedSoc.aria': 'Calculated state of charge',
  'kpi.calculatedSoc.foot': 'Hybrid OCV + Coulomb estimator',
  'kpi.rawSoc': 'Raw Inverter SoC',
  'kpi.rawSoc.vsCalculated': '{delta} vs calculated',
  'kpi.rawSoc.notReported': 'Raw SoC not reported',
  'kpi.rawSoc.unavailable': 'Calculated SoC unavailable',
  'kpi.rawSoc.foot': 'Side-by-side against estimator',
  'kpi.rawSoc.deltaUnit': ' pts',
  'overview.consumption.title': 'Current Home Consumption',
  'overview.consumption.aria': 'Current home consumption',
  'overview.consumption.subtitleWithPct': 'Load {value}%',
  'overview.consumption.subtitleNoPct': 'Live apartment load',
  'overview.consumption.pctOnly': 'Power not reported · load {value}%',
  'overview.consumption.estimated': 'Estimated from battery discharge',
  'overview.consumption.estimatedBadge': 'Est.',
  'overview.consumption.unavailable': 'Load power not reported by this inverter.',
  'overview.systemStatus.title': 'System Status',
  'overview.systemStatus.aria': 'System power status',
  'overview.systemStatus.runningOnBattery': 'Running on battery',
  'overview.systemStatus.runningOnBatteryDetail': 'Home is supplied by the battery',
  'overview.systemStatus.chargingFromGrid': 'Charging from grid',
  'overview.systemStatus.chargingFromGridDetail': 'Grid power is charging the battery',
  'overview.systemStatus.poweredByGrid': 'Powered by grid',
  'overview.systemStatus.poweredByGridDetail': 'Home is supplied by grid power',
  'overview.systemStatus.noRecentData': 'No recent data',
  'overview.systemStatus.noRecentDataDetail': 'Waiting for a fresh telemetry sample',
  'overview.systemStatus.smartessFreshness':
    'SmartESS cloud telemetry updates roughly every 5 minutes.',
  'overview.powerStatus.title': 'Power Status',
  'overview.powerStatus.aria': 'Battery and grid power status',
  'kpi.battery': 'Battery',
  'kpi.battery.charging': '+ Charging',
  'kpi.battery.discharging': '- Discharging',
  'kpi.battery.idle': 'Idle',
  'kpi.battery.voltage': 'Voltage',
  'kpi.battery.current': 'Current',
  'kpi.battery.power': 'Battery power',
  'kpi.battery.power.notReported': 'Battery power not reported',
  'kpi.gridLoad': 'Grid & Load',
  'kpi.gridLoad.gridVoltage': 'Grid voltage',
  'kpi.gridLoad.gridFrequency': 'Grid frequency',
  'kpi.gridLoad.loadPower': 'Load power',
  'kpi.gridLoad.loadPercent': 'Load {value}%',
  'kpi.gridLoad.loadPercentNone': 'Load % —',
  'kpi.gridLoad.online': 'Online',
  'kpi.gridLoad.offline': 'Offline',
  'kpi.gridLoad.hz': '{value} Hz',
  'kpi.gridLoad.hzNone': 'Hz —',

  // ---- runtime card -----------------------------------------------------
  'runtime.runtime': 'Estimated Runtime',
  'runtime.fullTime': 'Time to Full',
  'runtime.discharge': 'Until reserve at current discharge load',
  'runtime.charging': 'Charging at {current} · ETA to 100%',
  'runtime.noEta': 'Charging · ETA unavailable',
  'runtime.noLoad': 'Load too small for a meaningful estimate',
  'runtime.idle': 'Idle',
  'runtime.full': 'Fully charged',
  'runtime.noDischarge': 'No active discharge load',
  'runtime.chargingIdle': 'Charging / Idle',
  'runtime.zero': '0m',

  // ---- telemetry charts -------------------------------------------------
  'charts.soc.title': 'SoC Comparison',
  'charts.soc.subtitle': 'Calculated hybrid SoC vs inverter raw SoC over time',
  'charts.soc.legendCalculated': 'Calculated SoC',
  'charts.soc.legendRaw': 'Raw SoC',
  'charts.soc.singlePoint':
    'Only one sample recorded — dots are visible now; poll again to trace lines.',
  'charts.soc.caption':
    "Compares estimated SoC (OCV + coulomb counting) against the inverter's raw reported SoC.",
  'charts.power.title': 'Battery Power Signals',
  'charts.power.subtitle': 'Battery voltage and charge / discharge current over time',
  'charts.power.legendVoltage': 'Voltage (V)',
  'charts.power.legendCurrent': 'Current (A)',
  'charts.power.latest': 'Latest: {voltage} V · {current} A',
  'charts.power.latestRuntime': 'Latest: {voltage} V · {current} A · Runtime {runtime}',
  'charts.power.axisHint': 'Positive current = charging · Negative current = discharging',
  'charts.power.seriesVoltage': 'Battery Voltage',
  'charts.power.seriesCurrent': 'Battery Current',
  'charts.power.caption': 'Shows charge (+) and discharge (-) power flow over time.',
  'charts.load.title': 'Home Load / Consumption',
  'charts.load.subtitle': 'Apartment load power and inverter load percentage over time',
  'charts.load.legendWatts': 'Load power (W)',
  'charts.load.legendPercent': 'Load percent (%)',
  'charts.load.seriesWatts': 'Load power',
  'charts.load.seriesPercent': 'Load percent',
  'charts.load.caption':
    'Shows live apartment power draw in watts alongside inverter load percentage.',
  'charts.battery.title': 'Battery Voltage & Current',
  'charts.battery.subtitle': 'Battery voltage and signed current with a 0 A reference line',
  'charts.battery.legendVoltage': 'Voltage (V)',
  'charts.battery.legendCurrent': 'Current (A)',
  'charts.battery.seriesVoltage': 'Battery voltage',
  'charts.battery.seriesCurrent': 'Battery current',
  'charts.battery.zeroLine': '0 A',
  'charts.battery.caption':
    'Highlights voltage sag under load, charging plateaus, and current direction.',
  'charts.grid.title': 'Grid Voltage & Frequency',
  'charts.grid.subtitle': 'Utility grid voltage and frequency over time',
  'charts.grid.legendVoltage': 'Voltage (V)',
  'charts.grid.legendFrequency': 'Frequency (Hz)',
  'charts.grid.seriesVoltage': 'Grid voltage',
  'charts.grid.seriesFrequency': 'Grid frequency',
  'charts.grid.caption':
    'Tracks utility power stability, sags/spikes, and outage windows (0 V).',
  'charts.empty': 'No historical telemetry available yet.',
  'charts.loading': 'Loading chart history…',
  'charts.page.loading': 'Loading charts…',
  'charts.export': 'Export CSV',
  'charts.exporting': 'Exporting…',
  'charts.range.label': 'Chart time range',
  'charts.range.1h': '1h',
  'charts.range.6h': '6h',
  'charts.range.24h': '24h',
  'charts.range.7d': '7d',
  'charts.tooltip.value': 'Value',
  'charts.tooltip.soc': 'SoC',

  // ---- daily charts -----------------------------------------------------
  'daily.title': 'Daily Consumption & Grid',
  'daily.date.aria': 'Chart date',
  'daily.send': 'Send Chart for {date} to Telegram',
  'daily.sending': 'Sending…',
  'daily.send.disabledTitle': 'Load a daily report before sending it to Telegram',
  'daily.loading': 'Loading daily charts…',
  'daily.unavailable': 'Daily charts unavailable.',
  'daily.noTelemetry': 'No telemetry for this day.',
  'daily.consumption.title': 'Consumption',
  'daily.consumption.caption':
    'Visualizes the daily consumption trend, load distribution, and any estimated fallback values.',
  'daily.grid.title': 'Grid Power & Voltage',
  'daily.grid.subtitle': 'Central grid voltage with ON / OFF bands',
  'daily.grid.caption':
    'Shows daily grid voltage alongside ON/OFF windows to reveal outages and voltage swings.',
  'daily.series.measured': 'Consumption (W)',
  'daily.series.estimated': 'Estimated consumption (~W)',
  'daily.series.loadPercentFallback': 'Load % fallback',
  'daily.series.loadPercent': 'Load %',
  'daily.series.gridVoltage': 'Grid voltage (V)',
  'daily.summary': 'Outages: {count} · {minutes} min · Grid {range}',
  'daily.summary.noGrid': 'n/a',
  'daily.badge.none': 'No data',
  'daily.badge.mixed': 'Mixed W + %',
  'daily.badge.mixedWatts': 'Mixed W',
  'daily.badge.measured': 'Measured W',
  'daily.badge.estimated': 'Estimated W',
  'daily.badge.percent': '% load',
  'daily.subtitle.watts': 'Apartment consumption (W)',
  'daily.subtitle.percent': 'Load % of inverter rating',
  'daily.subtitle.mixed': 'Apartment consumption (W) + load % fallback',
  'daily.subtitle.measuredEstimated': 'Apartment consumption (measured + estimated W)',
  'daily.subtitle.estimated': 'Apartment consumption (~W estimated)',
  'daily.subtitle.none': 'No consumption data',

  // ---- profile summary --------------------------------------------------
  'profile.title': 'Battery Profile',
  'profile.subtitle': 'Resolved parameters used by the SoC engine',
  'profile.recalculate': 'Recalculate History',
  'profile.recalculating': 'Recalculating…',
  'profile.calibrate': 'Calibrate SoC',
  'profile.edit': 'Edit Profile',
  'profile.loading': 'Loading battery profile…',
  'profile.unavailable': 'Battery profile unavailable.',
  'profile.placeholder':
    'Placeholder voltage: resolved with {voltage} V because no telemetry has been recorded yet. Defaults refresh from the latest sample after a poll.',
  'profile.resolvedFrom': 'Resolved from latest telemetry voltage {voltage} V.',
  'profile.updated': 'Profile updated {time}',
  'profile.label.chemistry': 'Chemistry',
  'profile.label.nominalVoltage': 'Nominal voltage',
  'profile.label.capacity': 'Capacity',
  'profile.label.fullCharge': 'Full charge',
  'profile.label.cutoff': 'Cutoff',
  'profile.label.efficiency': 'Charge efficiency',
  'profile.label.tailCurrent': 'Tail current',
  'profile.label.internalResistance': 'Internal resistance',
  'profile.tag.auto': 'auto',
  'profile.tag.override': 'override',
  'profile.tag.default': 'default',
  'profile.recalc.none': 'No telemetry samples available to recalculate yet.',
  'profile.recalc.done': 'Recalculated {count} {noun} using the current battery profile.',
  'profile.recalc.sample': 'sample',
  'profile.recalc.samples': 'samples',

  // ---- profile drawer ---------------------------------------------------
  'drawer.title': 'Battery Profile',
  'drawer.subtitle': '{device} · overrides & resolved defaults',
  'drawer.resolved.title': 'Resolved Defaults',
  'drawer.resolved.subtitle':
    'Concrete values currently used by the SoC engine, computed from overrides and observed voltage.',
  'drawer.resolved.updated': 'Updated {time}',
  'drawer.placeholder':
    'Placeholder voltage: no telemetry yet, so the backend resolved defaults using {voltage} V as a placeholder. Auto-detected nominal voltage will update after the first poll.',
  'drawer.live': 'Resolved using the latest telemetry voltage: {voltage} V.',
  'drawer.overrides.title': 'Overrides',
  'drawer.overrides.subtitle':
    'Leave numeric fields blank to inherit the resolved default. Chemistry “Auto-detect” resets detection.',
  'drawer.chemistry': 'Chemistry',
  'drawer.chemistry.auto': 'Auto-detect (fallback AGM)',
  'drawer.chemistry.lifepo4': 'LiFePO4',
  'drawer.chemistry.agm': 'AGM',
  'drawer.chemistry.gel': 'Gel',
  'drawer.chemistry.liIon': 'Li-ion',
  'drawer.nominalVoltage': 'Nominal voltage',
  'drawer.nominalVoltage.auto': 'Auto (infer from voltage)',
  'drawer.resolved': 'Resolved: {value}',
  'drawer.capacity': 'Capacity (Ah)',
  'drawer.capacity.hint': 'Must be greater than 0.',
  'drawer.capacity.placeholder': 'Default: {value} Ah',
  'drawer.efficiency': 'Charge efficiency (0.5–1.0)',
  'drawer.efficiency.hint': 'Applied while charging.',
  'drawer.efficiency.placeholder': 'Default: {value}',
  'drawer.fullCharge': 'Full charge voltage (V)',
  'drawer.fullCharge.hint': 'Must be greater than cutoff voltage.',
  'drawer.fullCharge.placeholder': 'Default: {value} V',
  'drawer.cutoff': 'Cutoff voltage (V)',
  'drawer.cutoff.hint': 'Lower discharge threshold.',
  'drawer.cutoff.placeholder': 'Default: {value} V',
  'drawer.tailCurrent': 'Tail current (A)',
  'drawer.tailCurrent.hint': 'Full-charge detection window; must be ≥ 0.',
  'drawer.tailCurrent.placeholder': 'Default: {value} A',
  'drawer.ir': 'Internal resistance (Ω)',
  'drawer.ir.hint':
    'Leave blank to auto-scale by chemistry/voltage/capacity; set 0 to disable compensation.',
  'drawer.ir.placeholder': 'Default: {value} Ω',
  'drawer.save': 'Save Profile',
  'drawer.saving': 'Saving…',
  'drawer.reset': 'Reset',
  'drawer.saved': 'Profile saved. Resolved defaults refreshed.',
  'drawer.error.fixFields': 'Fix the highlighted battery profile fields before saving.',
  'drawer.error.capacity': 'Capacity must be a valid number.',
  'drawer.error.capacityPositive': 'Capacity must be greater than 0 Ah.',
  'drawer.error.fullCharge': 'Full charge voltage must be a valid number.',
  'drawer.error.fullChargePositive': 'Full charge voltage must be greater than 0 V.',
  'drawer.error.cutoff': 'Cutoff voltage must be a valid number.',
  'drawer.error.cutoffPositive': 'Cutoff voltage must be greater than 0 V.',
  'drawer.error.fullChargeVsCutoff':
    'Full charge voltage must be greater than cutoff voltage.',
  'drawer.error.efficiency': 'Charge efficiency must be a valid number.',
  'drawer.error.efficiencyRange': 'Charge efficiency must be between 0.5 and 1.0.',
  'drawer.error.tailCurrent': 'Tail current must be a valid number.',
  'drawer.error.tailCurrentRange': 'Tail current must be 0 A or greater.',
  'drawer.error.ir': 'Internal resistance must be a valid number.',
  'drawer.error.irRange': 'Internal resistance must be 0 or greater and at most 10 Ω.',
  'drawer.close.aria': 'Close battery profile drawer',

  // ---- events panel -----------------------------------------------------
  'events.title': 'Events Log',
  'events.subtitle': 'Recent grid, calibration, and battery transitions',
  'events.sendTest': 'Send Test Alert',
  'events.sendingTest': 'Sending...',
  'events.testSent': 'Test alert sent via {channel}',
  'events.testNotConfirmed': 'The notification service did not confirm the test alert.',
  'events.empty.title': 'No events recorded yet',
  'events.empty.body':
    'Grid loss/restore, full-charge calibration, and low-battery alerts will appear here as telemetry transitions are detected.',
  'events.count.aria': '{count} events',
  'events.showAll': 'Show all',
  'events.showFewer': 'Show fewer',

  // ---- settings ---------------------------------------------------------
  'settings.device.title': 'Device Management',
  'settings.device.subtitle': 'Current inverter details and device lifecycle actions',
  'settings.device.none': 'No device selected.',
  'settings.device.delete': 'Delete Device',
  'settings.interface.title': 'Interface & Polling',
  'settings.interface.subtitle': 'Language, automatic refresh, and backend connectivity',
  'settings.interface.language': 'Interface language',
  'settings.interface.autoRefresh': 'Auto-refresh every 15 seconds',
  'settings.interface.backend': 'Backend status',
  'settings.interface.version': 'Version {version}',
  'settings.notifications.title': 'Notifications',
  'settings.notifications.subtitle':
    'Send a localized test alert to verify delivery channels',
  'settings.notifications.send': 'Send Test Alert',
  'settings.notifications.sending': 'Sending...',
  'settings.notifications.sent': 'Test alert sent via {channel}',
  'settings.notifications.notConfirmed':
    'The notification service did not confirm the test alert.',
  'settings.notifications.error': 'Could not send test alert: {error}',
  'settings.security.title': 'Security',
  'settings.security.subtitle': 'API token stored in this browser',
  'settings.security.stored': 'An API token is stored in this browser.',
  'settings.security.missing': 'No API token is stored in this browser.',

  // ---- diagnostics ------------------------------------------------------
  'diagnostics.title': 'Battery Diagnostics',
  'diagnostics.subtitle': 'Derived from {count} stored telemetry samples',
  'diagnostics.confidence': '{level} confidence',
  'diagnostics.confidence.high': 'high',
  'diagnostics.confidence.medium': 'medium',
  'diagnostics.confidence.low': 'low',
  'diagnostics.soc.title': 'SoC Method Comparison',
  'diagnostics.soc.spread': 'Spread {value}',
  'diagnostics.soc.coulomb': 'Coulomb',
  'diagnostics.soc.energyWh': 'Energy Wh',
  'diagnostics.soc.ocv': 'IR-Compensated OCV',
  'diagnostics.soc.raw': 'Raw Inverter',
  'diagnostics.soc.noAnchor': 'No calibration anchor in the selected history window.',
  'diagnostics.soc.hoursSince': '{hours} h since calibration',
  'diagnostics.health.title': 'Battery Health',
  'diagnostics.health.efc': 'Equivalent Full Cycles',
  'diagnostics.health.throughput': 'Discharged / Charged',
  'diagnostics.health.ir': 'Estimated R_int',
  'diagnostics.health.irDetail': '{count} accepted sample pairs · measured / configured',
  'diagnostics.health.soh': 'State of Health',
  'diagnostics.health.sohInsufficient': 'Insufficient deep-discharge data',
  'diagnostics.note.fallback':
    'Estimates describe the combined battery bank; per-cell BMS telemetry is not available.',
  'diagnostics.refreshing': 'Refreshing diagnostics',
  'diagnostics.refresh': 'Refresh diagnostics',

  // ---- empty states -----------------------------------------------------
  'empty.onboarding.eyebrow': 'Getting started',
  'empty.onboarding.title': 'No inverters registered yet',
  'empty.onboarding.copy':
    'Register a device to start collecting normalized telemetry, estimating battery state of charge, and tracking grid and battery events. The built-in mock provider generates deterministic readings without vendor credentials.',
  'empty.onboarding.step1.title': '1. Register a device',
  'empty.onboarding.step1.body': 'Add a mock inverter with a unique external device ID.',
  'empty.onboarding.step2.title': '2. Poll the provider',
  'empty.onboarding.step2.body': 'Fetch a snapshot through the backend ingestion pipeline.',
  'empty.onboarding.step3.title': '3. Watch the telemetry',
  'empty.onboarding.step3.body':
    'SoC, runtime, power charts, profile defaults, and events update live.',
  'empty.onboarding.addMock': 'Add Mock Device',
  'empty.onboarding.addingMock': 'Adding mock device…',
  'empty.onboarding.customize': 'Customize in Add Device dialog',
  'empty.noTelemetry.eyebrow': 'Waiting for data',
  'empty.noTelemetry.title': 'No telemetry for {device} yet',
  'empty.noTelemetry.copy':
    'The device is registered and its battery profile is ready, but the backend has not recorded any telemetry samples. Run the first poll to fetch a snapshot, initialize the calculated SoC, and populate the charts and event log.',
  'empty.noTelemetry.poll': 'Run First Poll',
  'empty.noTelemetry.polling': 'Polling provider…',
  'empty.noTelemetry.footnote': 'Calls POST /api/v1/devices/<id>/poll and stores the normalized sample.',
  'empty.noSelection.eyebrow': 'No selection',
  'empty.noSelection.title': 'Select a device to view telemetry',
  'empty.noSelection.copy': 'Choose a registered inverter from the device switcher above.',
  'empty.connection.eyebrow': 'Connection problem',
  'empty.connection.title': 'Unable to load devices',
  'empty.connection.retry': 'Retry connection',
  'empty.telemetry.eyebrow': 'Telemetry unavailable',
  'empty.telemetry.title': 'Could not load telemetry for {device}',
  'empty.telemetry.unexpected': 'An unexpected error occurred.',
  'empty.loading.connecting': 'Connecting to Volt Pulse…',
  'empty.loading.connectingBody': 'Checking backend health and loading registered devices.',
  'empty.loading.telemetry': 'Loading telemetry for {device}…',
  'empty.loading.telemetryBody': 'Fetching latest sample, history, events, and battery profile.',

  // ---- API token modal --------------------------------------------------
  'auth.title': 'Unlock Volt Pulse',
  'auth.subtitle': 'Enter the API token configured for this server.',
  'auth.label': 'API token',
  'auth.placeholder': 'Paste API token',
  'auth.hint': 'The token is stored only in this browser and sent as a Bearer header.',
  'auth.unlock': 'Unlock',
  'auth.unlocking': 'Unlocking…',
  'auth.error.empty': 'Enter an API token to continue.',
  'auth.error.invalid': 'Invalid API token. Check the token and try again.',

  // ---- calibrate SoC modal ---------------------------------------------
  'calibrate.title': 'Calibrate SoC',
  'calibrate.subtitle': 'Anchor the latest telemetry sample at a known state of charge.',
  'calibrate.hint':
    'The latest sample is marked as a manual calibration and becomes the anchor for future Coulomb counting. You can recalculate history afterwards without losing this anchor.',
  'calibrate.label': 'State of charge (%)',
  'calibrate.placeholder': 'e.g. 62.5',
  'calibrate.current': 'Current calculated SoC: {soc}%.',
  'calibrate.enter': 'Enter the battery state of charge between 0 and 100%.',
  'calibrate.note': 'Note',
  'calibrate.notePlaceholder': 'e.g. Synced with battery BMS reading',
  'calibrate.apply': 'Apply Calibration',
  'calibrating': 'Calibrating…',
  'calibrate.error.empty': 'Enter a state of charge between 0 and 100%.',
  'calibrate.error.number': 'State of charge must be a valid number.',
  'calibrate.error.range': 'State of charge must be between 0 and 100%.',
  'calibrate.close.aria': 'Close calibrate SoC dialog',

  // ---- add device modal -------------------------------------------------
  'addDevice.title': 'Add Device',
  'addDevice.subtitle': 'Register an inverter with a supported provider.',
  'addDevice.provider': 'Provider',
  'addDevice.provider.mock.hint':
    'The built-in deterministic simulator. Provider names are case-insensitive.',
  'addDevice.provider.smartess.hint':
    'Polls real inverter telemetry from the SmartESS cloud. Credentials come from the backend .env (SMARTESS_USERNAME / SMARTESS_PASSWORD).',
  'addDevice.name': 'Name',
  'addDevice.namePlaceholder': 'Garage Inverter',
  'addDevice.externalId': 'External device ID',
  'addDevice.externalId.smartessHint':
    'Composed vendor identifiers (pn, sn, dc, addr). Duplicate IDs are rejected with HTTP 409.',
  'addDevice.externalId.mockHint':
    'Unique per provider; duplicates are rejected by the API with HTTP 409.',
  'addDevice.externalId.smartessPlaceholder': 'pn=PN-001|sn=SN-001|dc=DC-001|addr=1',
  'addDevice.externalId.mockPlaceholder': 'mock-inverter-001',
  'addDevice.model': 'Model',
  'addDevice.model.smartessPlaceholder': 'SmartESS Inverter',
  'addDevice.model.mockPlaceholder': 'VP-MOCK-48',
  'addDevice.serial': 'Serial number',
  'addDevice.serial.smartessPlaceholder': 'SN-001',
  'addDevice.serial.mockPlaceholder': 'MOCK-0001',
  'addDevice.add': 'Add Device',
  'addDevice.adding': 'Adding…',
  'addDevice.error.required': 'Device name and external device ID are required.',
  'addDevice.close.aria': 'Close add device dialog',

  // ---- app-level notices and errors ------------------------------------
  'app.footer.tagline': 'Volt Pulse · universal inverter monitoring',
  'app.footer.source': 'Data from',
  'app.notice.deviceCreated':
    'Device "{name}" registered. Run a poll to fetch its first telemetry sample.',
  'app.notice.deviceDeleted': 'Device deleted along with its telemetry history and events.',
  'app.notice.pollEvents': 'Poll complete · {count} new event recorded.',
  'app.notice.pollEventsPlural': 'Poll complete · {count} new events recorded.',
  'app.notice.pollStored': 'Poll complete · telemetry snapshot stored.',
  'app.notice.calibrated': 'State of charge calibrated to {soc}%.',
  'app.notice.recalculated':
    'Recalculated {count} telemetry {noun} using the current battery profile.',
  'app.notice.dailySent': 'Daily chart sent to Telegram ({day}).',
  'app.notice.dailyFallback':
    'Chart image unavailable; sent a text summary instead ({day}).',
  'app.error.noDevice': 'No device is selected.',
  'app.error.pollFailed': 'Poll failed: {error}',
  'app.error.refreshFailed': 'Could not refresh telemetry: {error}',
  'app.error.enterToken': 'Enter an API token to continue.',
  'app.device.mockName': 'Mock Inverter {index}',
} as const

export type MessageKey = keyof typeof en

const uk: Record<MessageKey, string> = {
  'errorBoundary.title': 'Не вдалося завантажити графіки',
  'errorBoundary.message':
    'Пакет графіків не вдалося відобразити. Решта панелі досі доступна — спробуйте завантажити графіки ще раз.',
  'errorBoundary.retry': 'Повторити графіки',

  'common.retry': 'Повторити',
  'common.cancel': 'Скасувати',
  'common.close': 'Закрити',
  'common.optional': 'необовʼязково',
  'common.dismiss': 'Закрити',

  'unit.v': 'В',
  'unit.a': 'А',
  'unit.w': 'Вт',
  'unit.hz': 'Гц',
  'unit.ah': 'А·год',
  'unit.ohm': 'Ом',
  'unit.hourShort': 'год',
  'unit.minuteShort': 'хв',
  'mode.grid': 'МЕРЕЖА',
  'mode.battery': 'БАТАРЕЯ',
  'mode.bypass': 'ОБХІД',
  'mode.fault': 'АВАРІЯ',
  'mode.unknown': 'НЕВІДОМО',
  'socMethod.ocv_init': 'OCV старт',
  'socMethod.coulomb': 'Кулонів',
  'socMethod.full_calibration': 'Повний заряд',
  'socMethod.manual_calibration': 'Ручне калібр.',
  'socMethod.unknown': 'Невідомо',
  'chemistry.auto': 'Автовизначення',
  'chemistry.lifepo4': 'LiFePO4',
  'chemistry.agm': 'AGM',
  'chemistry.gel': 'Гелева',
  'chemistry.li_ion': 'Li-ion',
  'eventType.grid_lost': 'Мережу втрачено',
  'eventType.grid_restored': 'Мережу відновлено',
  'eventType.soc_calibrated': 'SoC відкалібровано',
  'eventType.low_battery': 'Низький заряд',
  'eventType.battery_low': 'Низький заряд',
  'eventType.battery_critical': 'Критичний заряд',
  'eventType.telemetry_stale': 'Немає телеметрії',
  'eventType.telemetry_recovered': 'Телеметрію відновлено',
  'eventType.high_discharge': 'Високий струм розряду',
  'eventMessage.grid_lost': 'Інвертор перейшов на живлення від батареї.',
  'eventMessage.grid_restored': 'Інвертор повернувся до режиму мережі.',
  'eventMessage.low_battery': 'Низький заряд батареї.',
  'eventMessage.low_battery.detail':
    'Заряд батареї {soc}% на або нижче порогу {threshold}%.',
  'eventMessage.battery_critical': 'Критично низький заряд батареї.',
  'eventMessage.soc_calibrated': 'Заряд батареї відкалібровано.',
  'eventMessage.soc_calibrated.full':
    'Заряд батареї відкалібровано до {soc}% під час повного заряду.',
  'eventMessage.soc_calibrated.manual':
    'Заряд батареї відкалібровано вручну до {soc}%.',
  'eventMessage.soc_calibrated.withNote': '{message} Примітка: {note}',
  'eventMessage.telemetry_stale': 'Телеметрія від пристрою не надходить.',
  'eventMessage.telemetry_stale.detail':
    'Телеметрія від пристрою не надходила {minutes} хв.',
  'eventMessage.telemetry_recovered': 'Телеметрія відновилася.',
  'eventMessage.high_discharge': 'Виявлено високий струм розряду батареї.',
  'eventMessage.high_discharge.detail':
    'Високий струм розряду: {amps} А протягом {seconds} с.',
  'severity.info': 'Інфо',
  'severity.warning': 'Попередження',
  'severity.critical': 'Критично',

  'sidebar.nav.aria': 'Основна навігація',
  'sidebar.brand': 'Volt Pulse',
  'sidebar.nav.overview': 'Огляд',
  'sidebar.nav.charts': 'Графіки',
  'sidebar.nav.battery': 'Батарея та стан',
  'sidebar.nav.settings': 'Налаштування',
  'sidebar.collapse': 'Згорнути бічну панель',
  'sidebar.expand': 'Розгорнути бічну панель',
  'sidebar.close': 'Закрити меню навігації',
  'sidebar.version': 'v{version}',
  'page.overview.title': 'Огляд',
  'page.overview.description':
    'Поточний стан батареї, споживання вдома та стан мережі з першого погляду.',
  'page.charts.title': 'Графіки',
  'page.charts.description':
    'Історія SoC, сигнали потужності батареї та денні графіки споживання й мережі.',
  'page.battery.title': 'Батарея та стан',
  'page.battery.description':
    'Профіль батареї, керування калібруванням і розрахована діагностика стану.',
  'page.settings.title': 'Налаштування',
  'page.settings.description':
    'Пристрої, параметри інтерфейсу, сповіщення та безпека.',

  'header.subtitle': 'Консоль телеметрії інвертора',
  'header.openMenu': 'Відкрити меню навігації',
  'header.backend.ok': 'Сервер працює',
  'header.backend.checking': 'Перевірка сервера',
  'header.backend.error': 'Сервер недоступний',
  'header.backend.title': 'Готовність FastAPI-сервера',
  'header.autoRefresh': 'Автооновлення',
  'header.autoRefresh.title': 'Оновлювати дані кожні 15 секунд',
  'header.autoRefresh.interval': '15 с',
  'header.device': 'Пристрій',
  'header.noDevices': 'Пристрої не зареєстровано',
  'header.inactiveSuffix': ' (неактивний)',
  'header.addDevice': 'Додати пристрій',
  'header.pollNow': 'Опитувати',
  'header.polling': 'Опитування…',
  'header.batteryProfile': 'Профіль батареї',
  'header.delete': 'Видалити',
  'header.logout': 'Вийти / очистити токен',
  'header.logout.title': 'Видалити збережений API-токен із цього браузера',
  'header.menu': 'Меню',
  'header.menu.title': 'Більше дій',
  'header.language': 'Мова',
  'header.language.uk': 'UK',
  'header.language.en': 'EN',
  'header.language.title': 'Змінити мову інтерфейсу',

  'delete.title': 'Видалити «{name}»?',
  'delete.body':
    'Це назавжди видалить пристрій, профіль батареї, історію телеметрії та події.',
  'delete.confirm': 'Підтвердити видалення',
  'delete.deleting': 'Видалення…',

  'meta.externalId': 'Зовнішній ID',
  'meta.model': 'Модель',
  'meta.serial': 'Серійний номер',
  'meta.active': 'Активний',
  'meta.paused': 'Опитування призупинено',

  'kpi.calculatedSoc': 'Розрахований SoC',
  'kpi.calculatedSoc.aria': 'Розрахований рівень заряду',
  'kpi.calculatedSoc.foot': 'Гібридний оцінювач OCV + кулонів',
  'kpi.rawSoc': 'SoC інвертора',
  'kpi.rawSoc.vsCalculated': '{delta} до розрахунку',
  'kpi.rawSoc.notReported': 'SoC не повідомлено',
  'kpi.rawSoc.unavailable': 'Розрахований SoC недоступний',
  'kpi.rawSoc.foot': 'Порівняння з оцінювачем',
  'kpi.rawSoc.deltaUnit': ' в.п.',
  'overview.consumption.title': 'Поточне споживання вдома',
  'overview.consumption.aria': 'Поточне споживання вдома',
  'overview.consumption.subtitleWithPct': 'Навантаження {value}%',
  'overview.consumption.subtitleNoPct': 'Поточне навантаження квартири',
  'overview.consumption.pctOnly': 'Потужність не повідомлено · навантаження {value}%',
  'overview.consumption.estimated': 'Оцінка за розрядом батареї',
  'overview.consumption.estimatedBadge': 'Оцінка',
  'overview.consumption.unavailable': 'Цей інвертор не повідомляє потужність навантаження.',
  'overview.systemStatus.title': 'Стан системи',
  'overview.systemStatus.aria': 'Стан живлення системи',
  'overview.systemStatus.runningOnBattery': 'Працює від батареї',
  'overview.systemStatus.runningOnBatteryDetail': 'Живлення вдома здійснюється від батареї',
  'overview.systemStatus.chargingFromGrid': 'Заряджається від мережі',
  'overview.systemStatus.chargingFromGridDetail': 'Енергія з мережі заряджає батарею',
  'overview.systemStatus.poweredByGrid': 'Живлення від мережі',
  'overview.systemStatus.poweredByGridDetail': 'Живлення вдома здійснюється від мережі',
  'overview.systemStatus.noRecentData': 'Немає свіжих даних',
  'overview.systemStatus.noRecentDataDetail': 'Очікування нового зразка телеметрії',
  'overview.systemStatus.smartessFreshness':
    'Хмарна телеметрія SmartESS оновлюється приблизно кожні 5 хвилин.',
  'overview.powerStatus.title': 'Стан живлення',
  'overview.powerStatus.aria': 'Стан батареї та мережі',
  'kpi.battery': 'Батарея',
  'kpi.battery.charging': '+ Заряджання',
  'kpi.battery.discharging': '- Розряджання',
  'kpi.battery.idle': 'Очікування',
  'kpi.battery.voltage': 'Напруга',
  'kpi.battery.current': 'Струм',
  'kpi.battery.power': 'Потужність батареї',
  'kpi.battery.power.notReported': 'Потужність батареї не повідомлено',
  'kpi.gridLoad': 'Мережа та навантаження',
  'kpi.gridLoad.gridVoltage': 'Напруга мережі',
  'kpi.gridLoad.gridFrequency': 'Частота мережі',
  'kpi.gridLoad.loadPower': 'Потужність навантаження',
  'kpi.gridLoad.loadPercent': 'Навантаження {value}%',
  'kpi.gridLoad.loadPercentNone': 'Навантаження —',
  'kpi.gridLoad.online': 'Онлайн',
  'kpi.gridLoad.offline': 'Офлайн',
  'kpi.gridLoad.hz': '{value} Гц',
  'kpi.gridLoad.hzNone': 'Гц —',

  'runtime.runtime': 'Оцінка часу роботи',
  'runtime.fullTime': 'Час до повного заряду',
  'runtime.discharge': 'До резерву за поточним розрядом',
  'runtime.charging': 'Заряджання {current} · до 100%',
  'runtime.noEta': 'Заряджання · ETA недоступна',
  'runtime.noLoad': 'Навантаження замале для оцінки',
  'runtime.idle': 'Очікування',
  'runtime.full': 'Повністю заряджено',
  'runtime.noDischarge': 'Немає активного розряду',
  'runtime.chargingIdle': 'Заряджання / очікування',
  'runtime.zero': '0 хв',

  'charts.soc.title': 'Порівняння SoC',
  'charts.soc.subtitle': 'Розрахований гібридний SoC проти SoC інвертора',
  'charts.soc.legendCalculated': 'Розрахований SoC',
  'charts.soc.legendRaw': 'SoC інвертора',
  'charts.soc.singlePoint':
    'Записано лише один зразок — точки видно; опитуйте ще, щоб побудувати лінії.',
  'charts.soc.caption':
    'Порівнює оцінений SoC (OCV + кулонів облік) із власним значенням SoC інвертора.',
  'charts.power.title': 'Сигнали потужності батареї',
  'charts.power.subtitle': 'Напруга батареї та струм заряду / розряду в часі',
  'charts.power.legendVoltage': 'Напруга (В)',
  'charts.power.legendCurrent': 'Струм (А)',
  'charts.power.latest': 'Останнє: {voltage} В · {current} А',
  'charts.power.latestRuntime': 'Останнє: {voltage} В · {current} А · Робота {runtime}',
  'charts.power.axisHint': 'Додатний струм = заряджання · Відʼємний струм = розряджання',
  'charts.power.seriesVoltage': 'Напруга батареї',
  'charts.power.seriesCurrent': 'Струм батареї',
  'charts.power.caption': 'Показує потік потужності заряджання (+) і розряджання (-) у часі.',
  'charts.load.title': 'Навантаження / споживання вдома',
  'charts.load.subtitle':
    'Потужність навантаження квартири та відсоток навантаження інвертора в часі',
  'charts.load.legendWatts': 'Потужність (Вт)',
  'charts.load.legendPercent': 'Навантаження (%)',
  'charts.load.seriesWatts': 'Потужність навантаження',
  'charts.load.seriesPercent': 'Відсоток навантаження',
  'charts.load.caption':
    'Показує поточне споживання квартири у ватах разом із відсотком навантаження інвертора.',
  'charts.battery.title': 'Напруга та струм батареї',
  'charts.battery.subtitle': 'Напруга батареї та знаковий струм із лінією відліку 0 А',
  'charts.battery.legendVoltage': 'Напруга (В)',
  'charts.battery.legendCurrent': 'Струм (А)',
  'charts.battery.seriesVoltage': 'Напруга батареї',
  'charts.battery.seriesCurrent': 'Струм батареї',
  'charts.battery.zeroLine': '0 А',
  'charts.battery.caption':
    'Виділяє просідання напруги під навантаженням, плато заряджання та напрямок струму.',
  'charts.grid.title': 'Напруга та частота мережі',
  'charts.grid.subtitle': 'Напруга та частота мережі живлення в часі',
  'charts.grid.legendVoltage': 'Напруга (В)',
  'charts.grid.legendFrequency': 'Частота (Гц)',
  'charts.grid.seriesVoltage': 'Напруга мережі',
  'charts.grid.seriesFrequency': 'Частота мережі',
  'charts.grid.caption':
    'Відстежує стабільність мережі, просідання/сплески та періоди відключень (0 В).',
  'charts.empty': 'Історії телеметрії ще немає.',
  'charts.loading': 'Завантаження історії графіків…',
  'charts.page.loading': 'Завантаження графіків…',
  'charts.export': 'Експорт CSV',
  'charts.exporting': 'Експорт…',
  'charts.range.label': 'Часовий діапазон графіка',
  'charts.range.1h': '1г',
  'charts.range.6h': '6г',
  'charts.range.24h': '24г',
  'charts.range.7d': '7д',
  'charts.tooltip.value': 'Значення',
  'charts.tooltip.soc': 'SoC',

  'daily.title': 'Денне споживання та мережа',
  'daily.date.aria': 'Дата графіка',
  'daily.send': 'Надіслати графік за {date} у Telegram',
  'daily.sending': 'Надсилання…',
  'daily.send.disabledTitle': 'Завантажте денний звіт, перш ніж надсилати його в Telegram',
  'daily.loading': 'Завантаження денних графіків…',
  'daily.unavailable': 'Денні графіки недоступні.',
  'daily.noTelemetry': 'Немає телеметрії за цей день.',
  'daily.consumption.title': 'Споживання',
  'daily.consumption.caption':
    'Показує денний тренд споживання, розподіл навантаження та оцінені запасні значення.',
  'daily.grid.title': 'Мережа та напруга',
  'daily.grid.subtitle': 'Напруга центральної мережі зі смугами ON / OFF',
  'daily.grid.caption':
    'Показує денну напругу мережі разом із вікнами ON/OFF для виявлення відключень і коливань напруги.',
  'daily.series.measured': 'Споживання (Вт)',
  'daily.series.estimated': 'Оцінка споживання (~Вт)',
  'daily.series.loadPercentFallback': 'Навантаження % (запасний)',
  'daily.series.loadPercent': 'Навантаження %',
  'daily.series.gridVoltage': 'Напруга мережі (В)',
  'daily.summary': 'Відключення: {count} · {minutes} хв · Мережа {range}',
  'daily.summary.noGrid': 'н/д',
  'daily.badge.none': 'Немає даних',
  'daily.badge.mixed': 'Змішано Вт + %',
  'daily.badge.mixedWatts': 'Змішано Вт',
  'daily.badge.measured': 'Виміряно Вт',
  'daily.badge.estimated': 'Оцінка Вт',
  'daily.badge.percent': '% навантаження',
  'daily.subtitle.watts': 'Споживання квартири (Вт)',
  'daily.subtitle.percent': 'Навантаження у % від номіналу інвертора',
  'daily.subtitle.mixed': 'Споживання (Вт) + запасне навантаження %',
  'daily.subtitle.measuredEstimated': 'Споживання (виміряне + оцінене Вт)',
  'daily.subtitle.estimated': 'Споживання квартири (~Вт, оцінка)',
  'daily.subtitle.none': 'Немає даних про споживання',

  'profile.title': 'Профіль батареї',
  'profile.subtitle': 'Розраховані параметри для рушія SoC',
  'profile.recalculate': 'Перерахувати історію',
  'profile.recalculating': 'Перерахунок…',
  'profile.calibrate': 'Калібрувати SoC',
  'profile.edit': 'Редагувати профіль',
  'profile.loading': 'Завантаження профілю батареї…',
  'profile.unavailable': 'Профіль батареї недоступний.',
  'profile.placeholder':
    'Заглушкова напруга: розраховано з {voltage} В, бо телеметрії ще немає. Після опитування значення оновляться.',
  'profile.resolvedFrom': 'Розраховано за останньою напругою телеметрії {voltage} В.',
  'profile.updated': 'Профіль оновлено {time}',
  'profile.label.chemistry': 'Хімія',
  'profile.label.nominalVoltage': 'Номінальна напруга',
  'profile.label.capacity': 'Ємність',
  'profile.label.fullCharge': 'Повний заряд',
  'profile.label.cutoff': 'Відсічка',
  'profile.label.efficiency': 'ККД заряду',
  'profile.label.tailCurrent': 'Струм завершення',
  'profile.label.internalResistance': 'Внутрішній опір',
  'profile.tag.auto': 'авто',
  'profile.tag.override': 'вручну',
  'profile.tag.default': 'типово',
  'profile.recalc.none': 'Ще немає зразків телеметрії для перерахунку.',
  'profile.recalc.done': 'Перераховано {count} {noun} за поточним профілем батареї.',
  'profile.recalc.sample': 'зразок',
  'profile.recalc.samples': 'зразків',

  'drawer.title': 'Профіль батареї',
  'drawer.subtitle': '{device} · перевизначення та розраховані значення',
  'drawer.resolved.title': 'Розраховані значення',
  'drawer.resolved.subtitle':
    'Конкретні значення, які зараз використовує рушій SoC, обчислені з перевизначень і спостережуваної напруги.',
  'drawer.resolved.updated': 'Оновлено {time}',
  'drawer.placeholder':
    'Заглушкова напруга: телеметрії ще немає, тому сервер розрахував значення з {voltage} В. Автовизначення номінальної напруги оновиться після першого опитування.',
  'drawer.live': 'Розраховано за останньою напругою телеметрії: {voltage} В.',
  'drawer.overrides.title': 'Перевизначення',
  'drawer.overrides.subtitle':
    'Залиште числові поля порожніми, щоб успадкувати розраховане значення. «Автовизначення» хімії скидає вибір.',
  'drawer.chemistry': 'Хімія',
  'drawer.chemistry.auto': 'Автовизначення (типово AGM)',
  'drawer.chemistry.lifepo4': 'LiFePO4',
  'drawer.chemistry.agm': 'AGM',
  'drawer.chemistry.gel': 'Gel',
  'drawer.chemistry.liIon': 'Li-ion',
  'drawer.nominalVoltage': 'Номінальна напруга',
  'drawer.nominalVoltage.auto': 'Авто (за напругою)',
  'drawer.resolved': 'Розраховано: {value}',
  'drawer.capacity': 'Ємність (А·год)',
  'drawer.capacity.hint': 'Має бути більше 0.',
  'drawer.capacity.placeholder': 'Типово: {value} А·год',
  'drawer.efficiency': 'ККД заряду (0.5–1.0)',
  'drawer.efficiency.hint': 'Застосовується під час заряджання.',
  'drawer.efficiency.placeholder': 'Типово: {value}',
  'drawer.fullCharge': 'Напруга повного заряду (В)',
  'drawer.fullCharge.hint': 'Має бути більшою за напругу відсічки.',
  'drawer.fullCharge.placeholder': 'Типово: {value} В',
  'drawer.cutoff': 'Напруга відсічки (В)',
  'drawer.cutoff.hint': 'Нижній поріг розряду.',
  'drawer.cutoff.placeholder': 'Типово: {value} В',
  'drawer.tailCurrent': 'Струм завершення (А)',
  'drawer.tailCurrent.hint': 'Вікно виявлення повного заряду; має бути ≥ 0.',
  'drawer.tailCurrent.placeholder': 'Типово: {value} А',
  'drawer.ir': 'Внутрішній опір (Ом)',
  'drawer.ir.hint':
    'Залиште порожнім для авто-масштабу за хімією/напругою/ємністю; 0 вимикає компенсацію.',
  'drawer.ir.placeholder': 'Типово: {value} Ом',
  'drawer.save': 'Зберегти профіль',
  'drawer.saving': 'Збереження…',
  'drawer.reset': 'Скинути',
  'drawer.saved': 'Профіль збережено. Розраховані значення оновлено.',
  'drawer.error.fixFields': 'Виправте виділені поля профілю перед збереженням.',
  'drawer.error.capacity': 'Ємність має бути числом.',
  'drawer.error.capacityPositive': 'Ємність має бути більшою за 0 А·год.',
  'drawer.error.fullCharge': 'Напруга повного заряду має бути числом.',
  'drawer.error.fullChargePositive': 'Напруга повного заряду має бути більшою за 0 В.',
  'drawer.error.cutoff': 'Напруга відсічки має бути числом.',
  'drawer.error.cutoffPositive': 'Напруга відсічки має бути більшою за 0 В.',
  'drawer.error.fullChargeVsCutoff':
    'Напруга повного заряду має бути більшою за напругу відсічки.',
  'drawer.error.efficiency': 'ККД заряду має бути числом.',
  'drawer.error.efficiencyRange': 'ККД заряду має бути в межах 0.5–1.0.',
  'drawer.error.tailCurrent': 'Струм завершення має бути числом.',
  'drawer.error.tailCurrentRange': 'Струм завершення має бути 0 А або більше.',
  'drawer.error.ir': 'Внутрішній опір має бути числом.',
  'drawer.error.irRange': 'Внутрішній опір має бути від 0 до 10 Ом.',
  'drawer.close.aria': 'Закрити панель профілю батареї',

  'events.title': 'Журнал подій',
  'events.subtitle': 'Останні переходи мережі, калібрування та батареї',
  'events.sendTest': 'Надіслати тестовий сигнал',
  'events.sendingTest': 'Надсилання...',
  'events.testSent': 'Тестовий сигнал надіслано через {channel}',
  'events.testNotConfirmed': 'Сервіс сповіщень не підтвердив тестовий сигнал.',
  'events.empty.title': 'Подій ще немає',
  'events.empty.body':
    'Втрата/відновлення мережі, калібрування повного заряду та низький заряд зʼявляться тут у міру виявлення переходів телеметрії.',
  'events.count.aria': '{count} подій',
  'events.showAll': 'Показати всі',
  'events.showFewer': 'Показати менше',

  'settings.device.title': 'Керування пристроями',
  'settings.device.subtitle': 'Поточні дані інвертора та дії з пристроями',
  'settings.device.none': 'Пристрій не вибрано.',
  'settings.device.delete': 'Видалити пристрій',
  'settings.interface.title': 'Інтерфейс та опитування',
  'settings.interface.subtitle': 'Мова, автоматичне оновлення та стан сервера',
  'settings.interface.language': 'Мова інтерфейсу',
  'settings.interface.autoRefresh': 'Автооновлення кожні 15 секунд',
  'settings.interface.backend': 'Стан сервера',
  'settings.interface.version': 'Версія {version}',
  'settings.notifications.title': 'Сповіщення',
  'settings.notifications.subtitle':
    'Надішліть локалізований тестовий сигнал для перевірки каналів доставки',
  'settings.notifications.send': 'Надіслати тестовий сигнал',
  'settings.notifications.sending': 'Надсилання...',
  'settings.notifications.sent': 'Тестовий сигнал надіслано через {channel}',
  'settings.notifications.notConfirmed': 'Сервіс сповіщень не підтвердив тестовий сигнал.',
  'settings.notifications.error': 'Не вдалося надіслати тестовий сигнал: {error}',
  'settings.security.title': 'Безпека',
  'settings.security.subtitle': 'API-токен, збережений у цьому браузері',
  'settings.security.stored': 'API-токен збережено в цьому браузері.',
  'settings.security.missing': 'У цьому браузері немає збереженого API-токена.',

  'diagnostics.title': 'Діагностика батареї',
  'diagnostics.subtitle': 'На основі {count} збережених зразків телеметрії',
  'diagnostics.confidence': 'впевненість: {level}',
  'diagnostics.confidence.high': 'висока',
  'diagnostics.confidence.medium': 'середня',
  'diagnostics.confidence.low': 'низька',
  'diagnostics.soc.title': 'Порівняння методів SoC',
  'diagnostics.soc.spread': 'Розкид {value}',
  'diagnostics.soc.coulomb': 'Кулонів',
  'diagnostics.soc.energyWh': 'Енергія Вт·год',
  'diagnostics.soc.ocv': 'OCV з компенсацією R',
  'diagnostics.soc.raw': 'Інвертор',
  'diagnostics.soc.noAnchor': 'У вибраному вікні історії немає якоря калібрування.',
  'diagnostics.soc.hoursSince': '{hours} год після калібрування',
  'diagnostics.health.title': 'Стан батареї',
  'diagnostics.health.efc': 'Еквівалентні повні цикли',
  'diagnostics.health.throughput': 'Розряджено / заряджено',
  'diagnostics.health.ir': 'Оцінений R_int',
  'diagnostics.health.irDetail': '{count} прийнятих пар зразків · виміряний / налаштований',
  'diagnostics.health.soh': 'Стан здоровʼя (SoH)',
  'diagnostics.health.sohInsufficient': 'Недостатньо даних глибокого розряду',
  'diagnostics.note.fallback':
    'Оцінки описують батарейний банк загалом; телеметрії BMS по комірках немає.',
  'diagnostics.refreshing': 'Оновлення діагностики',
  'diagnostics.refresh': 'Оновити діагностику',

  'empty.onboarding.eyebrow': 'Початок роботи',
  'empty.onboarding.title': 'Інверторів ще не зареєстровано',
  'empty.onboarding.copy':
    'Зареєструйте пристрій, щоб збирати нормалізовану телеметрію, оцінювати заряд батареї та відстежувати події мережі й батареї. Вбудований mock-провайдер генерує детерміновані показники без облікових даних.',
  'empty.onboarding.step1.title': '1. Зареєструйте пристрій',
  'empty.onboarding.step1.body': 'Додайте mock-інвертор з унікальним зовнішнім ID.',
  'empty.onboarding.step2.title': '2. Опитуйте провайдера',
  'empty.onboarding.step2.body': 'Отримайте знімок через конвеєр прийому даних.',
  'empty.onboarding.step3.title': '3. Спостерігайте телеметрію',
  'empty.onboarding.step3.body':
    'SoC, час роботи, графіки потужності, профіль і події оновлюються наживо.',
  'empty.onboarding.addMock': 'Додати mock-пристрій',
  'empty.onboarding.addingMock': 'Додавання mock-пристрою…',
  'empty.onboarding.customize': 'Налаштувати в діалозі додавання',
  'empty.noTelemetry.eyebrow': 'Очікування даних',
  'empty.noTelemetry.title': 'Телеметрії для {device} ще немає',
  'empty.noTelemetry.copy':
    'Пристрій зареєстровано і профіль батареї готовий, але сервер ще не записав жодного зразка телеметрії. Виконайте перше опитування, щоб отримати знімок, ініціалізувати розрахований SoC і заповнити графіки та журнал подій.',
  'empty.noTelemetry.poll': 'Перше опитування',
  'empty.noTelemetry.polling': 'Опитування провайдера…',
  'empty.noTelemetry.footnote':
    'Викликає POST /api/v1/devices/<id>/poll і зберігає нормалізований зразок.',
  'empty.noSelection.eyebrow': 'Немає вибору',
  'empty.noSelection.title': 'Виберіть пристрій для перегляду телеметрії',
  'empty.noSelection.copy': 'Виберіть зареєстрований інвертор у перемикачі пристроїв вище.',
  'empty.connection.eyebrow': 'Проблема зʼєднання',
  'empty.connection.title': 'Не вдалося завантажити пристрої',
  'empty.connection.retry': 'Повторити зʼєднання',
  'empty.telemetry.eyebrow': 'Телеметрія недоступна',
  'empty.telemetry.title': 'Не вдалося завантажити телеметрію для {device}',
  'empty.telemetry.unexpected': 'Сталася непередбачена помилка.',
  'empty.loading.connecting': 'Підключення до Volt Pulse…',
  'empty.loading.connectingBody': 'Перевірка сервера та завантаження пристроїв.',
  'empty.loading.telemetry': 'Завантаження телеметрії для {device}…',
  'empty.loading.telemetryBody':
    'Отримання останнього зразка, історії, подій і профілю батареї.',

  'auth.title': 'Розблокувати Volt Pulse',
  'auth.subtitle': 'Введіть API-токен, налаштований для цього сервера.',
  'auth.label': 'API-токен',
  'auth.placeholder': 'Вставте API-токен',
  'auth.hint': 'Токен зберігається лише в цьому браузері та надсилається як Bearer-заголовок.',
  'auth.unlock': 'Розблокувати',
  'auth.unlocking': 'Розблокування…',
  'auth.error.empty': 'Введіть API-токен, щоб продовжити.',
  'auth.error.invalid': 'Недійсний API-токен. Перевірте токен і спробуйте ще раз.',

  'calibrate.title': 'Калібрувати SoC',
  'calibrate.subtitle': 'Закріпіть останній зразок телеметрії на відомому рівні заряду.',
  'calibrate.hint':
    'Останній зразок позначається як ручне калібрування і стає якорем для подальшого підрахунку кулонів. Історію можна перерахувати пізніше, не втративши цей якір.',
  'calibrate.label': 'Рівень заряду (%)',
  'calibrate.placeholder': 'напр. 62.5',
  'calibrate.current': 'Поточний розрахований SoC: {soc}%.',
  'calibrate.enter': 'Введіть рівень заряду від 0 до 100%.',
  'calibrate.note': 'Примітка',
  'calibrate.notePlaceholder': 'напр. Звірено з BMS батареї',
  'calibrate.apply': 'Застосувати калібрування',
  'calibrating': 'Калібрування…',
  'calibrate.error.empty': 'Введіть рівень заряду від 0 до 100%.',
  'calibrate.error.number': 'Рівень заряду має бути числом.',
  'calibrate.error.range': 'Рівень заряду має бути в межах 0–100%.',
  'calibrate.close.aria': 'Закрити діалог калібрування SoC',

  'addDevice.title': 'Додати пристрій',
  'addDevice.subtitle': 'Зареєструйте інвертор із підтримуваним провайдером.',
  'addDevice.provider': 'Провайдер',
  'addDevice.provider.mock.hint':
    'Вбудований детермінований симулятор. Назви провайдерів нечутливі до регістру.',
  'addDevice.provider.smartess.hint':
    'Опитує реальну телеметрію інвертора з хмари SmartESS. Облікові дані беруться з .env сервера (SMARTESS_USERNAME / SMARTESS_PASSWORD).',
  'addDevice.name': 'Назва',
  'addDevice.namePlaceholder': 'Інвертор у гаражі',
  'addDevice.externalId': 'Зовнішній ID пристрою',
  'addDevice.externalId.smartessHint':
    'Складені ідентифікатори (pn, sn, dc, addr). Дублікати відхиляються з HTTP 409.',
  'addDevice.externalId.mockHint':
    'Унікальний для провайдера; дублікати відхиляються API з HTTP 409.',
  'addDevice.externalId.smartessPlaceholder': 'pn=PN-001|sn=SN-001|dc=DC-001|addr=1',
  'addDevice.externalId.mockPlaceholder': 'mock-inverter-001',
  'addDevice.model': 'Модель',
  'addDevice.model.smartessPlaceholder': 'Інвертор SmartESS',
  'addDevice.model.mockPlaceholder': 'VP-MOCK-48',
  'addDevice.serial': 'Серійний номер',
  'addDevice.serial.smartessPlaceholder': 'SN-001',
  'addDevice.serial.mockPlaceholder': 'MOCK-0001',
  'addDevice.add': 'Додати пристрій',
  'addDevice.adding': 'Додавання…',
  'addDevice.error.required': 'Потрібні назва пристрою та зовнішній ID.',
  'addDevice.close.aria': 'Закрити діалог додавання пристрою',

  'app.footer.tagline': 'Volt Pulse · універсальний моніторинг інверторів',
  'app.footer.source': 'Дані з',
  'app.notice.deviceCreated':
    'Пристрій «{name}» зареєстровано. Виконайте опитування, щоб отримати перший зразок.',
  'app.notice.deviceDeleted': 'Пристрій видалено разом з історією телеметрії та подіями.',
  'app.notice.pollEvents': 'Опитування завершено · {count} нова подія.',
  'app.notice.pollEventsPlural': 'Опитування завершено · {count} нових подій.',
  'app.notice.pollStored': 'Опитування завершено · знімок телеметрії збережено.',
  'app.notice.calibrated': 'Рівень заряду відкалібровано до {soc}%.',
  'app.notice.recalculated': 'Перераховано {count} {noun} за поточним профілем батареї.',
  'app.notice.dailySent': 'Денний графік надіслано в Telegram ({day}).',
  'app.notice.dailyFallback': 'Зображення недоступне; надіслано текстовий підсумок ({day}).',
  'app.error.noDevice': 'Пристрій не вибрано.',
  'app.error.pollFailed': 'Помилка опитування: {error}',
  'app.error.refreshFailed': 'Не вдалося оновити телеметрію: {error}',
  'app.error.enterToken': 'Введіть API-токен, щоб продовжити.',
  'app.device.mockName': 'Mock-інвертор {index}',
}

export const MESSAGES: Record<Locale, Record<MessageKey, string>> = { en, uk }

/** BCP-47 tag used for Intl formatting. */
export function localeTag(locale: Locale): string {
  return locale === 'uk' ? 'uk-UA' : 'en-US'
}

/** Lowercased primary language subtag, e.g. `uk-UA` -> `uk`. */
export function primaryLanguage(tag: string): string {
  return tag.trim().replace(/_/g, '-').split('-')[0].toLowerCase()
}

/**
 * Pick a locale from an ordered list of preferred languages.
 *
 * Ukrainian and Russian both select `uk`; English selects `en`; the first
 * matching preference wins, and anything else falls back to `en`.
 */
export function detectLocale(languages: readonly string[] | null | undefined): Locale {
  for (const tag of languages ?? []) {
    if (!tag) {
      continue
    }
    const primary = primaryLanguage(tag)
    if (primary === 'uk' || primary === 'ru') {
      return 'uk'
    }
    if (primary === 'en') {
      return 'en'
    }
  }
  return 'en'
}

/** A manual override always wins over browser preferences. */
export function resolveLocale(
  stored: string | null | undefined,
  languages: readonly string[] | null | undefined,
): Locale {
  if (stored === 'en' || stored === 'uk') {
    return stored
  }
  return detectLocale(languages)
}

function browserLanguages(): readonly string[] {
  if (typeof navigator === 'undefined') {
    return []
  }
  if (navigator.languages && navigator.languages.length > 0) {
    return navigator.languages
  }
  return navigator.language ? [navigator.language] : []
}

export function readStoredLocale(): Locale | null {
  try {
    const value = window.localStorage.getItem(LOCALE_STORAGE_KEY)
    return value === 'en' || value === 'uk' ? value : null
  } catch {
    return null
  }
}

export function storeLocale(locale: Locale): void {
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale)
  } catch {
    // Storage can be unavailable in private browsing; the choice still applies in memory.
  }
}

/** Detect the initial locale from storage, then browser preferences. */
export function initialLocale(): Locale {
  return resolveLocale(readStoredLocale(), browserLanguages())
}

export type TranslateParams = Record<string, string | number>

/** Look up a message and interpolate `{name}` placeholders. */
export function translate(locale: Locale, key: MessageKey, params?: TranslateParams): string {
  const template = MESSAGES[locale][key]
  if (!params) {
    return template
  }
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    const value = params[name]
    return value === undefined ? match : String(value)
  })
}
