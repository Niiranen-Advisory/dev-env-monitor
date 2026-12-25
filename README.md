# Developer environment monitor

A Power Automate cloud flow that emails a daily report on the Power Platform developer environments in your tenant: their state, when they were last used, what Microsoft's cleanup rules will do to them next, and what changed since the previous run.

It was built for the [deprecation of unmanaged developer environments](https://devenv.niiranenadvisory.com/): Microsoft marks them suspended from 15 December 2026 and deletes them from 15 January 2027. The report shows which of your environments are affected and catches the moment their status changes.

![Sample report email](docs/sample-email.png)

*Sample with made-up data.*

> **Status: preview.** Tested in one tenant in December 2026. Expect rough edges and report them as issues.

## What you get

- One email a day (06:00 UTC by default) to the recipients you choose.
- For each developer environment: managed or unmanaged, state (including **Suspended**, as the admin center shows it, with the environment's own deletion date), overall last activity, last Power Automate, Power Apps and Copilot Studio activity, and what happens next under Microsoft's rules.
- A list of changes since the last run, including an environment becoming suspended: state, reason or notification changes, blocked operations, new lifecycle operations, new environments, and environments that disappeared, with the date until which an admin can still recover them.
- A link to each environment's page in the Power Platform admin center.

## Requirements

- A **Power Platform administrator** account to own the flow. The Power Platform for Admins connector returns every environment only to Power Platform admins; an environment admin sees only their own environments ([connector reference](https://learn.microsoft.com/connectors/powerplatformforadmins/)).
- An environment with **Dataverse** to import the solution into. Any environment works; the flow reads the whole tenant.
- **OneDrive for Business** for the flow owner. The flow keeps a small state file there between runs.
- Four connections, created during import: Power Platform for Admins, Power Platform for Admins V2, Office 365 Outlook and OneDrive for Business. All four are standard connectors, so no premium Power Automate licence is needed.

## Install

1. Download `DevEnvMonitor_x_x_x_x.zip` from [Releases](../../releases).
2. In [Power Automate](https://make.powerautomate.com), select the target environment, then **Solutions** > **Import solution**, and choose the zip.
3. Create or select a connection for each of the four connection references. Sign in as the admin who will own the flow.
4. Set the environment variables. Only **Recipients** is required; see [Configuration](#configuration).
5. Select **Import**. When it finishes, open the solution and turn on the flow **Developer environment monitor** if it is off.
6. Open the flow and select **Run**. The first email says "baseline saved"; changes are reported from the next run on.

**Upgrading:** import the newer zip over the existing solution. Your environment variable values and the state file are kept. The flow can stay off after an upgrade, so check it and turn it on.

To see what a report with changes looks like, set **Test mode** to `true`, turn the flow off and on again, and run it. The subject starts with `[TEST]`, the changes are simulated, and the real state file is left alone. Set it back to `false` afterwards.

## Configuration

All settings are solution environment variables. After changing a value, turn the flow off and on again: flows keep the previous value until then.

| Variable | Default | Meaning |
| --- | --- | --- |
| Recipients | (required) | Email addresses for the report, separated by semicolons |
| Tenant label | `auto` | Name shown under the report title; `auto` uses the domain of the first recipient |
| Environment types | `Developer` | Comma-separated types to include, such as `Developer,Sandbox` |
| Time zone | `UTC` | Windows time zone ID for times in the report, such as `W. Europe Standard Time` |
| State folder | `/Apps/DevEnvMonitor` | OneDrive folder for `state.json` |
| Managed warning days | `45` | Inactive days after which a managed developer environment counts as at risk |
| Show guide link | `true` | Show the panel that links to the guide on unmanaged developer environments |
| Test mode | `false` | Simulate changes and write `state-test.json` instead of `state.json` |

To change the schedule, edit the flow's **Recurrence** trigger.

## How it works

Details in [docs/how-it-works.md](docs/how-it-works.md): data sources, the rules behind "what happens next", the state file format and the change rules.

Two things to know:

- **Last activity comes from an undocumented field.** The flow asks the Power Platform for Admins connector to include `properties/lastActivity`, which is what the admin center's Last activity column shows. Microsoft can change it without notice. If it disappears, the report says so and carries on without it.
- **Overall last activity is not the same as use.** It includes Dataverse background activity, so an environment nobody has opened in months can still show yesterday's date. The product dates (Automate, Apps, Copilot Studio) are the better signal of real use.

## State file

The flow keeps the previous run in `state.json` in the flow owner's OneDrive, under the state folder. It is plain JSON, about 250 bytes per environment. Delete it to start over: the next run saves a new baseline. If the owner's OneDrive is lost, the only effect is a new baseline.

## Build from source

The solution source in `src/DevEnvMonitor` is generated. Edit `build/build_flow.py` or `email/template.html`, then run:

```bash
python3 build/build_flow.py   # regenerates src/DevEnvMonitor
./scripts/pack.sh             # also packs dist/DevEnvMonitor_<version>.zip (needs the Power Platform CLI, pac)
```

## About

Made by [Niiranen Advisory](https://niiranenadvisory.com/). Licensed under [MIT No Attribution](LICENSE): use, change and share it freely, no credit required. Not affiliated with or endorsed by Microsoft. Guide to the developer environment changes: [devenv.niiranenadvisory.com](https://devenv.niiranenadvisory.com/).
