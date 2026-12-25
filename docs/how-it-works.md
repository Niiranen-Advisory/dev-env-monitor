# How it works

## Run order

1. **Read state.** Read `state.json` from the owner's OneDrive. A missing file, invalid JSON or an unknown `schema` value means first run: the report says "baseline saved" and lists no changes.
2. **Test mode (optional).** Alter the saved state in memory so the change list has something to show: the first environment's state and blocked operations change, the previous run moves 30 days back so recent lifecycle operations count as new, and a made-up environment appears as deleted. The first environment also loses its suspension marker in the simulated state, so a suspended environment shows up as newly suspended.
3. **List environments.** Power Platform for Admins, *List Environments as Admin*, with `$expand=properties/lastActivity` and API version `2021-04-01`, following `nextLink` page by page. Keep the configured environment types.
4. **Per environment.** Power Platform for Admins V2, *Get lifecycle operations for environment* (the latest five). Compare with the saved state, work out the risk and "what happens next", and build the table row.
5. **Missing environments.** Environments in the saved state that are no longer listed are reported once as "no longer listed", then kept in the state for 28 days, the window in which an admin can recover a deleted environment.
6. **Send the report.** Office 365 Outlook, *Send an email (V2)*, High importance when there are changes.
7. **Write state.** Update `state.json`, or create it on the first run. The state is written after the email, so a failed send cannot hide a change. A failed write sends a separate "state file not saved" email.

If the main part fails, a "FAILED" email goes to the recipients with the error.

## What happens next

| Environment | Shown as |
| --- | --- |
| Not enabled | `State: <state> (<reason>)`, at risk |
| Suspended (marked for deprecation) | `Suspended · deleted on <date> · N days`, at risk. The date is the environment's own deletion time from the API, the same as the countdown in the admin center. |
| Developer, unmanaged, not yet suspended | `Deleted from 15 Jan 2027 · N days`, at risk. Activity does not help: Microsoft deletes these regardless. |
| Developer, managed, inactive for at least the warning days | `Inactive N days · disabled at 60`, at risk |
| Developer, managed, otherwise | `Kept while active (60-day rule)` |

Managed means the environment's protection level is `Standard` (Managed Environments turned on). Sources: Microsoft Learn, [Automatic deletion of Power Platform environments](https://learn.microsoft.com/power-platform/admin/automatic-environment-cleanup) and [Important changes: deprecation of unmanaged developer environments](https://learn.microsoft.com/power-platform/important-changes-coming), checked December 2026.

Other environment types can be included with the *Environment types* variable. They are listed with their state, activity and changes; "what happens next" shows `-` for them, because their cleanup rules depend on tenant settings the flow cannot read.

## Changes reported

| Field | Reported when |
| --- | --- |
| Runtime state (`states.runtime.id`) | It changes, for example Enabled → Disabled |
| Runtime reason (`states.runtime.runtimeReasonCode`) | It changes |
| Notification state (`notificationMetadata.state`) | It changes |
| Suspension (`deprecation.reason`) | It appears, for example `UnmanagedDeveloper`, or disappears. Reported with the deletion date |
| Deletion date (`expirationTime`, only while suspended) | It changes |
| Blocked operations (`lifecycleOperationsEnforcement.disallowedOperations`) | The count changes |
| Managed status, type | They change |
| Lifecycle operations | One started after the previous run |
| Environment | It is new, or no longer listed |

Last activity dates are shown in the table but not reported as changes, because they move every day.

## State file format

`state.json`, schema `devenv-monitor/1`:

```json
{
  "schema": "devenv-monitor/1",
  "run": "2026-12-16T06:00:00Z",
  "env": [
    {
      "id": "00000000-0000-0000-0000-000000000000",
      "n": "Contoso Dev",
      "t": "Developer",
      "m": 0,
      "s": "Enabled",
      "r": "NotSpecified",
      "ns": "NotSpecified",
      "dx": 14,
      "dp": "UnmanagedDeveloper",
      "ex": "2027-01-19",
      "la": "2026-12-15",
      "gone": null
    }
  ]
}
```

| Key | Meaning |
| --- | --- |
| `id` | Environment ID |
| `n`, `t`, `m` | Name, type, managed (1) or unmanaged (0) |
| `s`, `r`, `ns` | Runtime state, runtime reason code, notification state |
| `dx` | Number of blocked lifecycle operations |
| `dp`, `ex` | Deprecation reason and deletion date (empty when not suspended). Missing in state files from 0.1.1, so the first 0.1.2 run reports suspended environments as a change |
| `la` | Overall last activity date |
| `gone` | Date the environment was first missing, or null |

## Data caveats

- `$expand=properties/lastActivity` is not documented. It returns the same dates as the admin center's Last activity column, plus per-product dates under `environmentPartnerLastActivity`. A product date of `0001-01-01` means no recorded activity.
- Overall last activity follows Dataverse activity, which includes background work. Use the product dates to judge real use.
- Suspension is not a state. When the admin center shows an environment as **Suspended** (first seen 25 December 2026), `states.runtime.id` still says `Enabled`. The suspension shows up only in the undocumented `properties.deprecation.reason` (`UnmanagedDeveloper`), and the deletion time in `properties.expirationTime`. The flow reads both and shows the environment as Suspended, like the admin center. Microsoft can change these fields without notice.
