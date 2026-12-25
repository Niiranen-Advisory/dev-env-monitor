"""Generate the solution flow JSON for Developer environment monitor.

Reads email/template.html and writes the cloud flow definition into the unpacked
solution under src/DevEnvMonitor/Workflows/. Configuration comes from solution
environment variables; connections from connection references.

Usage: python3 build/build_flow.py   (then scripts/pack.sh)
"""
import json
import os
import re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V1 = "shared_powerplatformforadmins"
V2 = "shared_powerplatformadminv2"
O365 = "shared_office365"
OD = "shared_onedriveforbusiness"

PREFIX = "na_DevEnvMonitor_"
# (schema suffix, display name, default value or None if required, description)
ENV_VARS = [
    ("Recipients", "Recipients", None,
     "Email addresses that receive the report, separated by semicolons."),
    ("TenantLabel", "Tenant label", "auto",
     "Name shown in the report subtitle. auto uses the domain of the first recipient."),
    ("EnvironmentTypes", "Environment types", "Developer",
     "Comma-separated environment types to include, for example Developer or Developer,Sandbox."),
    ("TimeZone", "Time zone", "UTC",
     "Windows time zone ID for times shown in the report, for example W. Europe Standard Time or FLE Standard Time."),
    ("StateFolder", "State folder", "/Apps/DevEnvMonitor",
     "OneDrive folder of the flow owner where the flow keeps state.json between runs."),
    ("ManagedWarnDays", "Managed warning days", "45",
     "Days of inactivity after which a managed developer environment is shown as at risk (disabled at 60)."),
    ("ShowGuideLink", "Show guide link", "true",
     "true or false: show the panel linking to the guide on unmanaged developer environments."),
    ("TestMode", "Test mode", "false",
     "true or false: simulate changes against the saved state and write state-test.json instead of state.json."),
]


assert all(dv is None or dv.strip() for _, _, dv, _ in ENV_VARS), \
    "Optional environment variables need a non-empty default, or the flow cannot turn on after import"


def P(suffix):
    name = next(d for s_, d, _, _ in ENV_VARS if s_ == suffix)
    return f"parameters('{name} ({PREFIX}{suffix})')"


CONFIG = {
    "recipients": f"@{P('Recipients')}",
    "tenantLabel": f"@if(or(empty(trim({P('TenantLabel')})), equals(toLower(trim({P('TenantLabel')})), 'auto')), last(split(trim(first(split({P('Recipients')}, ';'))), '@')), {P('TenantLabel')})",
    "environmentTypes": f"@split(replace({P('EnvironmentTypes')}, ' ', ''), ',')",
    "timeZone": f"@{P('TimeZone')}",
    "stateFolder": f"@{P('StateFolder')}",
    "stateFile": "state.json",
    "logoUrl": "https://devenv.niiranenadvisory.com/na/brand/na-wordmark-email.png",
    "deletionDate": "2027-01-15T00:00:00Z",
    "managedWarnDays": f"@int({P('ManagedWarnDays')})",
    "showGuideLink": f"@equals(toLower(trim({P('ShowGuideLink')})), 'true')",
    "testMode": f"@equals(toLower(trim({P('TestMode')})), 'true')",
    "flowName": "Developer environment monitor",
}
DAY = 864000000000  # ticks per day


def conn(api, op, params):
    return {"type": "OpenApiConnection", "inputs": {
        "host": {"apiId": f"/providers/Microsoft.PowerApps/apis/{api}", "connectionName": api, "operationId": op},
        "parameters": params}}


def ra(*names, status=("Succeeded",)):
    return {n: list(status) for n in names}


def var(name, typ, value):
    return {"type": "InitializeVariable", "inputs": {"variables": [{"name": name, "type": typ, "value": value}]}}


def chain(acts):
    """Give each action in insertion order a runAfter on the previous one (unless set)."""
    prev = None
    for k, a in acts.items():
        if prev and "runAfter" not in a:
            a["runAfter"] = ra(prev)
        prev = k
    return acts


def load_template():
    s = open(os.path.join(HERE, "email", "template.html"), encoding="utf-8").read()
    shell, frag = s.split("<!-- ===================== FRAGMENTS", 1)
    shell = re.sub(r"<!--.*?-->", "", shell, flags=re.S)
    shell = re.sub(r"\n\s*\n", "\n", shell)

    def f(label):
        m = re.search(re.escape(label) + r"[^:]*:\n(.*?)\n\n", frag + "\n\n", re.S)
        return m.group(1).replace("\n-->", "").strip()

    return {
        "shell": shell.strip(),
        "row": f("ROW (one"),
        "cta": f("CTA_BLOCK"),
        "ok": f("STATUS_BLOCK, no changes"),
        "changes": f("STATUS_BLOCK, changes"),
    }


def esc(expr):
    return f"replace(replace(replace(string({expr}),'&','&amp;'),'<','&lt;'),'>','&gt;')"


def build():
    t = load_template()
    # First-run box, derived from the "no changes" box with a neutral tint.
    t["first"] = (t["ok"].replace("#f3f7f3", "#f6f5f2").replace("#b9cdbb", "#cfccc3")
                  .replace("No changes since the last run.",
                           "First run: baseline saved to OneDrive. Changes are reported from the next run.{{ITEMS}}"))
    t["ok"] = t["ok"].replace("No changes since the last run.", "No changes since the last run.{{ITEMS}}")

    A = {}
    A["Config"] = {"type": "Compose", "inputs": CONFIG}
    A["Tpl_Shell"] = {"type": "Compose", "inputs": t["shell"]}
    A["Tpl_Row"] = {"type": "Compose", "inputs": t["row"]}
    A["Tpl_CTA"] = {"type": "Compose", "inputs": t["cta"]}
    A["Tpl_OK"] = {"type": "Compose", "inputs": t["ok"]}
    A["Tpl_First"] = {"type": "Compose", "inputs": t["first"]}
    A["Tpl_Changes"] = {"type": "Compose", "inputs": t["changes"]}
    A["Init_RunStart"] = var("RunStart", "string", "@utcNow()")
    A["Init_StateIn"] = var("StateIn", "object", {"schema": "", "run": "", "env": []})
    A["Init_FirstRun"] = var("FirstRun", "boolean", True)
    A["Init_Envs"] = var("Envs", "array", [])
    A["Init_SkipToken"] = var("SkipToken", "string", "")
    A["Init_Rows"] = var("Rows", "array", [])
    A["Init_Alerts"] = var("Alerts", "array", [])
    A["Init_Info"] = var("Info", "array", [])
    A["Init_StateParts"] = var("StateParts", "array", [])
    A["Init_RiskCount"] = var("RiskCount", "integer", 0)
    A["Init_UnmanagedCount"] = var("UnmanagedCount", "integer", 0)
    cfg = "outputs('Config')"
    path = f"concat({cfg}?['stateFolder'],'/',{cfg}?['stateFile'])"

    # --- read previous state (a missing or unreadable file means first run) ---
    rs = {}
    rs["Read_State"] = conn(OD, "GetFileContentByPath", {"path": f"@{path}", "inferContentType": False})
    rs["Parse_State"] = {"type": "Compose", "inputs":
        "@json(if(contains(string(body('Read_State')),'$content'), base64ToString(body('Read_State')?['$content']), string(body('Read_State'))))"}
    rs["If_Schema_OK"] = {"type": "If",
        "expression": {"equals": ["@outputs('Parse_State')?['schema']", "devenv-monitor/1"]},
        "actions": chain({
            "Set_StateIn": {"type": "SetVariable", "inputs": {"name": "StateIn", "value": "@outputs('Parse_State')"}},
            "Set_FirstRun_False": {"type": "SetVariable", "inputs": {"name": "FirstRun", "value": False}},
        }), "else": {"actions": {}}}
    A["Read_Previous_State"] = {"type": "Scope", "actions": chain(rs)}

    # --- test mode: simulate changes against the previous state ------------------
    fake = ('{"id":"00000000-0000-0000-0000-000000000000","n":"Simulated deleted environment","t":"Developer",'
            '"m":0,"s":"Enabled","r":"NotSpecified","ns":"NotSpecified","dx":14,"dp":"UnmanagedDeveloper","ex":"2027-01-19","la":"2026-11-01","gone":null}')
    env0 = "first(variables('StateIn')?['env'])"
    A["If_Test_Mode"] = {"type": "If", "runAfter": ra("Read_Previous_State", status=("Succeeded", "Failed", "Skipped", "TimedOut")),
        "expression": {"and": [{"equals": [f"@{cfg}?['testMode']", True]}, {"equals": ["@variables('FirstRun')", False]}]},
        "actions": chain({
            "Simulated_State": {"type": "Compose", "inputs": (
                "@setProperty(setProperty(variables('StateIn'), 'run', addDays(variables('StateIn')?['run'], -30)), 'env', "
                f"union(createArray(setProperty(setProperty(setProperty(setProperty({env0}, 's', 'Disabled'), 'dx', sub({env0}?['dx'], 1)), 'dp', ''), 'ex', '')), "
                f"skip(variables('StateIn')?['env'], 1), createArray(json('{fake}'))))")},
            "Set_Simulated_State": {"type": "SetVariable", "inputs": {"name": "StateIn", "value": "@outputs('Simulated_State')"}},
        }), "else": {"actions": {}}}

    # --- main ---------------------------------------------------------------
    M = {}
    page = {}
    page["If_First_Page"] = {"type": "If", "expression": {"equals": ["@empty(variables('SkipToken'))", True]},
        "actions": {"List_First": conn(V1, "Get-AdminEnvironment", {
            "$expand": "properties/lastActivity", "api-version": "2021-04-01"})},
        "else": {"actions": {"List_Next": conn(V1, "Get-AdminEnvironment", {
            "$expand": "properties/lastActivity", "api-version": "2021-04-01",
            "$skiptoken": "@variables('SkipToken')"})}}}
    page["Page"] = {"type": "Compose", "inputs": "@coalesce(body('List_First'), body('List_Next'))"}
    page["Filter_Types"] = {"type": "Query", "inputs": {
        "from": "@coalesce(outputs('Page')?['value'], json('[]'))",
        "where": f"@contains({cfg}?['environmentTypes'], item()?['properties']?['environmentSku'])"}}
    page["Merge_Envs"] = {"type": "Compose", "inputs": "@union(variables('Envs'), body('Filter_Types'))"}
    page["Set_Envs"] = {"type": "SetVariable", "inputs": {"name": "Envs", "value": "@outputs('Merge_Envs')"}}
    page["Set_SkipToken"] = {"type": "SetVariable", "inputs": {"name": "SkipToken", "value":
        "@if(empty(outputs('Page')?['nextLink']), '', decodeUriComponent(first(split(last(split(outputs('Page')?['nextLink'], '%24skiptoken=')), '&'))))"}}
    M["List_All_Pages"] = {"type": "Until", "expression": "@empty(variables('SkipToken'))",
        "limit": {"count": 50, "timeout": "PT30M"}, "actions": chain(page)}

    M["With_Activity"] = {"type": "Query", "inputs": {"from": "@variables('Envs')",
        "where": "@not(empty(item()?['properties']?['lastActivity']))"}}
    M["If_Activity_Missing"] = {"type": "If",
        "expression": {"and": [{"greater": ["@length(variables('Envs'))", 0]},
                               {"equals": ["@length(body('With_Activity'))", 0]}]},
        "actions": {"Info_Activity_Missing": {"type": "AppendToArrayVariable", "inputs": {"name": "Info", "value":
            "<li>Last activity was missing from the admin API response. Microsoft may have changed the undocumented field this report relies on.</li>"}}},
        "else": {"actions": {}}}

    # --- per environment ------------------------------------------------------
    e = "items('Each_Environment')"
    p = f"{e}?['properties']"
    L = {}
    L["Get_Operations"] = conn(V2, "GetOperationsForEnvironment", {
        "environmentId": f"@{e}?['name']", "limit": "5", "api-version": "2024-10-01"})
    L["Ops"] = {"type": "Compose", "runAfter": ra("Get_Operations", status=("Succeeded", "Failed")),
        "inputs": "@coalesce(body('Get_Operations')?['collection'], json('[]'))"}
    L["Prev_Match"] = {"type": "Query", "inputs": {"from": "@coalesce(variables('StateIn')?['env'], json('[]'))",
        "where": f"@equals(item()?['id'], {e}?['name'])"}}
    L["New_Ops"] = {"type": "Query", "inputs": {"from": "@outputs('Ops')", "where":
        "@if(variables('FirstRun'), false, greater(ticks(item()?['startTime']), ticks(variables('StateIn')?['run'])))"}}
    L["New_Op_Names"] = {"type": "Select", "inputs": {"from": "@body('New_Ops')", "select":
        "@concat(string(item()?['name']), ' by ', string(item()?['requestedBy']?['displayName']), ' (', string(item()?['status']), ')')"}}
    lat = f"{p}?['lastActivity']?['lastActivity']?['lastActivityTime']"
    L["Cur"] = {"type": "Compose", "inputs": {
        "id": f"@{e}?['name']",
        "n": f"@{p}?['displayName']",
        "t": f"@{p}?['environmentSku']",
        "m": f"@if(equals({p}?['governanceConfiguration']?['protectionLevel'],'Standard'),1,0)",
        "s": f"@string({p}?['states']?['runtime']?['id'])",
        "r": f"@string({p}?['states']?['runtime']?['runtimeReasonCode'])",
        "ns": f"@string({p}?['notificationMetadata']?['state'])",
        "dx": f"@length(coalesce({p}?['lifecycleOperationsEnforcement']?['disallowedOperations'], json('[]')))",
        "dp": f"@string(coalesce({p}?['deprecation']?['reason'], ''))",
        "ex": f"@if(or(empty({p}?['deprecation']), empty({p}?['expirationTime'])), '', formatDateTime({p}?['expirationTime'], 'yyyy-MM-dd'))",
        "la": f"@if(empty({lat}), '', formatDateTime({lat}, 'yyyy-MM-dd'))",
        "gone": None}}
    L["Prev"] = {"type": "Compose", "inputs": "@first(body('Prev_Match'))"}
    cur, prv = "outputs('Cur')", "outputs('Prev')"

    def diff(key, label):
        return (f"if(equals(string({prv}?['{key}']), string({cur}?['{key}'])), '', "
                f"concat('{label} ', string({prv}?['{key}']), ' → ', string({cur}?['{key}']), '; '))")
    L["Changes"] = {"type": "Compose", "inputs": (
        "@if(variables('FirstRun'), '', if(equals(" + prv + ", null), 'new developer environment; ', concat("
        + diff("s", "state") + ", " + diff("r", "reason") + ", " + diff("ns", "notification state") + ", "
        + "if(equals(string(coalesce(" + prv + "?['dp'], '')), " + cur + "?['dp']), '', if(empty(" + cur + "?['dp']), 'no longer marked for deprecation; ', concat('suspended (deprecation: ', " + cur + "?['dp'], if(empty(" + cur + "?['ex']), '', concat(', deletion on ', formatDateTime(" + cur + "?['ex'], 'd MMM yyyy'))), '); '))), "
        + "if(or(empty(" + cur + "?['ex']), empty(string(coalesce(" + prv + "?['ex'], ''))), equals(string(" + prv + "?['ex']), " + cur + "?['ex'])), '', concat('deletion date ', string(" + prv + "?['ex']), ' → ', " + cur + "?['ex'], '; ')), "
        + diff("dx", "blocked operations") + ", " + diff("m", "managed") + ", " + diff("t", "type") + ", "
        "if(equals(length(body('New_Ops')), 0), '', concat('lifecycle operation: ', join(body('New_Op_Names'), ', '), '; '))"
        ")))")}
    L["If_Changed"] = {"type": "If", "expression": {"not": {"equals": ["@outputs('Changes')", ""]}},
        "actions": {"Append_Alert": {"type": "AppendToArrayVariable", "inputs": {"name": "Alerts", "value":
            "@concat('<li><strong>', " + esc(cur + "?['n']") + ", '</strong>: ', " + esc("if(endsWith(outputs('Changes'), '; '), substring(outputs('Changes'), 0, sub(length(outputs('Changes')), 2)), outputs('Changes'))") + ", '</li>')"}}},
        "else": {"actions": {}}}
    L["Append_State"] = {"type": "AppendToArrayVariable", "inputs": {"name": "StateParts", "value": f"@string({cur})"}}

    # risk and "what happens next"
    L["Calc"] = {"type": "Compose", "inputs": {
        "developer": f"@equals({cur}?['t'], 'Developer')",
        "unmanaged": f"@and(equals({cur}?['t'], 'Developer'), equals({cur}?['m'], 0))",
        "enabled": f"@equals({cur}?['s'], 'Enabled')",
        "suspended": f"@not(empty({cur}?['dp']))",
        "daysToOwnDeletion": f"@if(empty({cur}?['ex']), -1, div(sub(ticks({cur}?['ex']), ticks(variables('RunStart'))), {DAY}))",
        "daysToDeletion": f"@div(sub(ticks({cfg}?['deletionDate']), ticks(variables('RunStart'))), {DAY})",
        "daysInactive": f"@if(empty({cur}?['la']), -1, div(sub(ticks(variables('RunStart')), ticks({cur}?['la'])), {DAY}))"}}
    c = "outputs('Calc')"
    L["At_Risk"] = {"type": "Compose", "inputs":
        f"@or(not({c}?['enabled']), {c}?['suspended'], {c}?['unmanaged'], and({c}?['developer'], greaterOrEquals({c}?['daysInactive'], {cfg}?['managedWarnDays'])))"}
    L["Next_Text"] = {"type": "Compose", "inputs": (
        f"@if(not({c}?['enabled']), concat('State: ', {cur}?['s'], if(equals({cur}?['r'],'NotSpecified'), '', concat(' (', {cur}?['r'], ')'))), "
        f"if({c}?['suspended'], if(empty({cur}?['ex']), 'Suspended · deletion date not given', concat('Suspended · deleted on ', formatDateTime({cur}?['ex'],'d MMM yyyy'), ' · ', string(max({c}?['daysToOwnDeletion'], 0)), ' days')), "
        f"if({c}?['unmanaged'], if(greater({c}?['daysToDeletion'], 0), concat('Deleted from ', formatDateTime({cfg}?['deletionDate'],'d MMM yyyy'), ' · ', string({c}?['daysToDeletion']), ' days'), 'Deletion phase has started'), "
        f"if(not({c}?['developer']), '-', if(greaterOrEquals({c}?['daysInactive'], {cfg}?['managedWarnDays']), concat('Inactive ', string({c}?['daysInactive']), ' days · disabled at 60'), 'Kept while active (60-day rule)')))))")}
    L["If_At_Risk"] = {"type": "If", "expression": {"equals": ["@outputs('At_Risk')", True]},
        "actions": {"Increment_Risk": {"type": "IncrementVariable", "inputs": {"name": "RiskCount", "value": 1}}},
        "else": {"actions": {}}}
    L["If_Unmanaged"] = {"type": "If", "expression": {"equals": [f"@{c}?['unmanaged']", True]},
        "actions": {"Increment_Unmanaged": {"type": "IncrementVariable", "inputs": {"name": "UnmanagedCount", "value": 1}}},
        "else": {"actions": {}}}

    pp = f"{p}?['lastActivity']?['environmentPartnerLastActivity']"

    def prod(key, label):
        v = f"{pp}?['{key}']?['lastActivityTime']"
        return f"if(or(empty({v}), startsWith(string({v}),'0001')), '', concat('{label} ', formatDateTime({v},'d MMM yyyy')))"
    L["Product_Parts"] = {"type": "Query", "inputs": {"from":
        f"@createArray({prod('powerAutomateLastActivity','Automate')}, {prod('powerAppsLastActivity','Apps')}, {prod('powerVirtualAgentsLastActivity','Copilot Studio')})",
        "where": "@not(empty(item()))"}}
    row_tokens = [
        ("ENV_ID", f"{cur}?['id']"),
        ("NAME", esc(cur + "?['n']")),
        ("TYPE", f"string({cur}?['t'])"),
        ("MANAGED", f"if(equals({cur}?['m'],1),'managed','unmanaged')"),
        ("STATE", f"if(and(equals({cur}?['s'], 'Enabled'), not(empty({cur}?['dp']))), 'Suspended', {cur}?['s'])"),
        ("LAST_ACTIVITY", f"if(empty({cur}?['la']), 'None recorded', formatDateTime({cur}?['la'],'d MMM yyyy'))"),
        ("PRODUCT_ACTIVITY", "if(empty(body('Product_Parts')), 'No product activity recorded', join(body('Product_Parts'), ' · '))"),
        ("NEXT", "outputs('Next_Text')"),
        ("NOTE_COLOR", "if(outputs('At_Risk'), '#b3261e', '#1a1a18')"),
    ]
    row = "outputs('Tpl_Row')"
    for k, v in row_tokens:
        row = f"replace({row}, '{{{{{k}}}}}', {v})"
    L["Append_Row"] = {"type": "AppendToArrayVariable", "inputs": {"name": "Rows", "value": "@" + row}}
    M["Each_Environment"] = {"type": "Foreach", "foreach": "@variables('Envs')", "actions": chain(L),
        "runtimeConfiguration": {"concurrency": {"repetitions": 1}}}

    # --- environments that disappeared -----------------------------------------
    M["Current_IDs"] = {"type": "Select", "inputs": {"from": "@variables('Envs')", "select": "@item()?['name']"}}
    M["Missing"] = {"type": "Query", "inputs": {"from": "@coalesce(variables('StateIn')?['env'], json('[]'))",
        "where": "@not(contains(body('Current_IDs'), item()?['id']))"}}
    g = {}
    g["Gone_Date"] = {"type": "Compose", "inputs": "@coalesce(items('Each_Missing')?['gone'], formatDateTime(variables('RunStart'),'yyyy-MM-dd'))"}
    g["Recover_Until"] = {"type": "Compose", "inputs": "@formatDateTime(addDays(outputs('Gone_Date'), 28), 'd MMM yyyy')"}
    g["If_Within_Recovery"] = {"type": "If", "expression": {"less": [
        "@ticks(variables('RunStart'))", "@ticks(addDays(outputs('Gone_Date'), 28))"]},
        "actions": chain({
            "Keep_Gone": {"type": "AppendToArrayVariable", "inputs": {"name": "StateParts", "value":
                "@string(setProperty(items('Each_Missing'), 'gone', outputs('Gone_Date')))"}},
            "If_Newly_Gone": {"type": "If", "expression": {"equals": ["@empty(items('Each_Missing')?['gone'])", True]},
                "actions": {"Alert_Gone": {"type": "AppendToArrayVariable", "inputs": {"name": "Alerts", "value":
                    "@concat('<li><strong>', replace(string(items('Each_Missing')?['n']),'<','&lt;'), '</strong>: no longer listed (deleted?). An admin can recover it until ', outputs('Recover_Until'), '.</li>')"}}},
                "else": {"actions": {"Info_Gone": {"type": "AppendToArrayVariable", "inputs": {"name": "Info", "value":
                    "@concat('<li>', replace(string(items('Each_Missing')?['n']),'<','&lt;'), ': missing since ', formatDateTime(outputs('Gone_Date'),'d MMM yyyy'), ', recoverable until ', outputs('Recover_Until'), '.</li>')"}}}}},
        }), "else": {"actions": {}}}
    M["Each_Missing"] = {"type": "Foreach", "foreach": "@body('Missing')", "actions": chain(g),
        "runtimeConfiguration": {"concurrency": {"repetitions": 1}}}

    # --- email --------------------------------------------------------------------
    info = "if(empty(variables('Info')), '', concat('<ul style=\"margin:6px 0 0 0;padding-left:18px;font-size:13px;\">', join(variables('Info'), ''), '</ul>'))"
    M["Status_Block"] = {"type": "Compose", "inputs": (
        f"@if(variables('FirstRun'), replace(outputs('Tpl_First'), '{{{{ITEMS}}}}', {info}), "
        f"if(empty(variables('Alerts')), replace(outputs('Tpl_OK'), '{{{{ITEMS}}}}', {info}), "
        f"replace(outputs('Tpl_Changes'), '{{{{ITEMS}}}}', concat(join(variables('Alerts'), ''), join(variables('Info'), '')))))")}
    tokens = [
        ("LOGO_URL", f"{cfg}?['logoUrl']"),
        ("TENANT", f"{cfg}?['tenantLabel']"),
        ("RUN_TIME", "convertFromUtc(variables('RunStart'), outputs('Config')?['timeZone'], 'd MMM yyyy, HH:mm')"),
        ("ENV_COUNT", "string(length(variables('Envs')))"),
        ("RISK_COUNT", "string(variables('RiskCount'))"),
        ("CHANGE_COUNT", "string(length(variables('Alerts')))"),
        ("STATUS_BLOCK", "outputs('Status_Block')"),
        ("ROWS", "join(variables('Rows'), '')"),
        ("CTA_BLOCK", f"if(and({cfg}?['showGuideLink'], greater(variables('UnmanagedCount'), 0)), outputs('Tpl_CTA'), '')"),
        ("FLOW_NAME", f"{cfg}?['flowName']"),
    ]
    body = "outputs('Tpl_Shell')"
    for k, v in tokens:
        body = f"replace({body}, '{{{{{k}}}}}', {v})"
    M["Email_Body"] = {"type": "Compose", "inputs": "@" + body}
    M["Send_Report"] = conn(O365, "SendEmailV2", {
        "emailMessage/To": f"@{cfg}?['recipients']",
        "emailMessage/Subject": ("@concat(if(" + cfg + "?['testMode'], '[TEST] ', ''), 'Developer environment monitor: ', if(variables('FirstRun'), 'baseline saved', "
                                 "if(empty(variables('Alerts')), 'no changes', concat(string(length(variables('Alerts'))), ' change(s)'))), "
                                 "' (', string(length(variables('Envs'))), ' environments, ', string(variables('RiskCount')), ' at risk)')"),
        "emailMessage/Body": "@outputs('Email_Body')",
        "emailMessage/Importance": "@if(empty(variables('Alerts')), 'Normal', 'High')"})
    A["Main"] = {"type": "Scope", "actions": chain(M),
                 "runAfter": ra("If_Test_Mode")}

    # --- write the new state after the mail --------------------------------------
    W = {}
    W["New_State"] = {"type": "Compose", "inputs":
        "@concat('{\"schema\":\"devenv-monitor/1\",\"run\":\"', variables('RunStart'), '\",\"env\":[', join(variables('StateParts'), ','), ']}')"}
    wfile = f"if({cfg}?['testMode'], 'state-test.json', {cfg}?['stateFile'])"
    wpath = f"concat({cfg}?['stateFolder'],'/',{wfile})"
    W["Get_State_Meta"] = conn(OD, "GetFileMetadataByPath", {"path": f"@{wpath}"})
    W["Update_State"] = conn(OD, "UpdateFile", {"id": "@body('Get_State_Meta')?['Id']", "body": "@outputs('New_State')"})
    W["Update_State"]["runAfter"] = ra("Get_State_Meta")
    W["Create_State"] = conn(OD, "CreateFile", {"folderPath": f"@{cfg}?['stateFolder']",
        "name": f"@{wfile}", "body": "@outputs('New_State')"})
    W["Create_State"]["runAfter"] = ra("Get_State_Meta", status=("Failed",))
    A["Write_State"] = {"type": "Scope", "actions": chain(W), "runAfter": ra("Main")}
    A["Check_State_Written"] = {"type": "If", "runAfter": ra("Write_State", status=("Succeeded", "Failed", "Skipped", "TimedOut")),
        "expression": {"or": [{"equals": ["@actions('Update_State')?['status']", "Succeeded"]},
                              {"equals": ["@actions('Create_State')?['status']", "Succeeded"]}]},
        "actions": {},
        "else": {"actions": chain({
            "State_Failure_Mail": conn(O365, "SendEmailV2", {
                "emailMessage/To": f"@{cfg}?['recipients']",
                "emailMessage/Subject": "Developer environment monitor: state file not saved",
                "emailMessage/Body": f"@concat('<p>The report was sent, but the state file could not be written to OneDrive (', {path}, '). The next run will report changes against the older state, or start a new baseline.</p><pre>', string(result('Write_State')), '</pre>')",
                "emailMessage/Importance": "High"}),
            "Terminate_State": {"type": "Terminate", "runAfter": ra("State_Failure_Mail", status=("Succeeded", "Failed")),
                "inputs": {"runStatus": "Failed", "runError": {"code": "StateNotSaved", "message": "State file not written"}}},
        })}}
    A["On_Failure"] = {"type": "Scope", "runAfter": ra("Main", status=("Failed", "TimedOut")), "actions": chain({
        "Failure_Mail": conn(O365, "SendEmailV2", {
            "emailMessage/To": f"@{cfg}?['recipients']",
            "emailMessage/Subject": "Developer environment monitor FAILED",
            "emailMessage/Body": "@concat('<p>The developer environment monitor failed. Run ', workflow()?['run']?['name'], '.</p><pre>', string(result('Main')), '</pre>')",
            "emailMessage/Importance": "High"}),
        "Terminate_Failed": {"type": "Terminate", "runAfter": ra("Failure_Mail", status=("Succeeded", "Failed")),
            "inputs": {"runStatus": "Failed", "runError": {"code": "MonitorFailed", "message": "Main scope failed"}}},
    })}

    chain(A)
    return {
        "$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
        "contentVersion": "1.0.0.0",
        "parameters": dict({"$connections": {"defaultValue": {}, "type": "Object"},
                            "$authentication": {"defaultValue": {}, "type": "SecureObject"}},
                           **{f"{d} ({PREFIX}{sfx})": {"defaultValue": dv or "", "type": "String",
                                                         "metadata": {"schemaName": PREFIX + sfx, "description": desc}}
                              for sfx, d, dv, desc in ENV_VARS}),
        "description": "Developer environment monitor: daily email on developer environments (state, last activity, "
                       "lifecycle operations, changes since the last run). State in the owner's OneDrive. "
                       "Source: github.com/Niiranen-Advisory/dev-env-monitor",
        "triggers": {"Daily": {"type": "Recurrence", "recurrence": {
            "frequency": "Day", "interval": 1, "timeZone": "UTC",
            "schedule": {"hours": ["6"], "minutes": [0]}}}},
        "actions": A,
    }


CONN_REFS = {
    V1: ("PPAdmin", "Power Platform for Admins"),
    V2: ("PPAdminV2", "Power Platform for Admins V2"),
    O365: ("Outlook", "Office 365 Outlook"),
    OD: ("OneDrive", "OneDrive for Business"),
}
SOLUTION = os.path.join(HERE, "src", "DevEnvMonitor")
WORKFLOW_ID = "5b0c6f2e-6d1a-4f0e-9d3c-2a7e1f4b8c91"
WORKFLOW_FILE = "DeveloperEnvironmentMonitor-" + WORKFLOW_ID.upper()


def write_solution(defn):
    wf = os.path.join(SOLUTION, "Workflows")
    os.makedirs(wf, exist_ok=True)
    flow = {"properties": {
        "connectionReferences": {api: {"runtimeSource": "embedded",
                                       "connection": {"connectionReferenceLogicalName": PREFIX + key},
                                       "api": {"name": api}} for api, (key, _) in CONN_REFS.items()},
        "definition": defn, "templateName": None}, "schemaVersion": "1.0.0.0"}
    with open(os.path.join(wf, WORKFLOW_FILE + ".json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(flow, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    with open(os.path.join(wf, WORKFLOW_FILE + ".json.data.xml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"""<?xml version="1.0" encoding="utf-8"?>
<Workflow WorkflowId="{{{WORKFLOW_ID}}}" Name="Developer environment monitor" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <JsonFileName>/Workflows/{WORKFLOW_FILE}.json</JsonFileName>
  <Type>1</Type>
  <Subprocess>0</Subprocess>
  <Category>5</Category>
  <Mode>0</Mode>
  <Scope>4</Scope>
  <OnDemand>0</OnDemand>
  <TriggerOnCreate>0</TriggerOnCreate>
  <TriggerOnDelete>0</TriggerOnDelete>
  <AsyncAutodelete>0</AsyncAutodelete>
  <SyncWorkflowLogOnFailure>0</SyncWorkflowLogOnFailure>
  <StateCode>1</StateCode>
  <StatusCode>2</StatusCode>
  <RunAs>1</RunAs>
  <IsTransacted>1</IsTransacted>
  <IntroducedVersion>1.0.0.0</IntroducedVersion>
  <IsCustomizable>1</IsCustomizable>
  <BusinessProcessType>0</BusinessProcessType>
  <IsCustomProcessingStepAllowedForOtherPublishers>1</IsCustomProcessingStepAllowedForOtherPublishers>
  <ModernFlowType>0</ModernFlowType>
  <PrimaryEntity>none</PrimaryEntity>
  <LocalizedNames>
    <LocalizedName languagecode="1033" description="Developer environment monitor" />
  </LocalizedNames>
</Workflow>
""")
    for sfx, disp, dv, desc in ENV_VARS:
        d = os.path.join(SOLUTION, "environmentvariabledefinitions", PREFIX + sfx)
        os.makedirs(d, exist_ok=True)
        default = "" if not dv else f"\n  <defaultvalue>{dv}</defaultvalue>"
        with open(os.path.join(d, "environmentvariabledefinition.xml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"""<environmentvariabledefinition schemaname="{PREFIX}{sfx}">{default}
  <description default="{desc}">
    <label description="{desc}" languagecode="1033" />
  </description>
  <displayname default="{disp}">
    <label description="{disp}" languagecode="1033" />
  </displayname>
  <introducedversion>1.0.0.0</introducedversion>
  <iscustomizable>1</iscustomizable>
  <isrequired>{1 if dv is None else 0}</isrequired>
  <secretstore>0</secretstore>
  <type>100000000</type>
</environmentvariabledefinition>
""")
    refs = "".join(f"""    <connectionreference connectionreferencelogicalname="{PREFIX}{key}">
      <connectionreferencedisplayname>Developer environment monitor - {name}</connectionreferencedisplayname>
      <connectorid>/providers/Microsoft.PowerApps/apis/{api}</connectorid>
      <iscustomizable>1</iscustomizable>
      <promptingbehavior>0</promptingbehavior>
      <statecode>0</statecode>
      <statuscode>1</statuscode>
    </connectionreference>
""" for api, (key, name) in CONN_REFS.items())
    other = os.path.join(SOLUTION, "Other")
    os.makedirs(other, exist_ok=True)
    with open(os.path.join(other, "Customizations.xml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"""<?xml version="1.0" encoding="utf-8"?>
<ImportExportXml xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Entities />
  <Roles />
  <Workflows />
  <FieldSecurityProfiles />
  <Templates />
  <EntityMaps />
  <EntityRelationships />
  <OrganizationSettings />
  <optionsets />
  <CustomControls />
  <EntityDataProviders />
  <connectionreferences>
{refs}  </connectionreferences>
  <Languages>
    <Language>1033</Language>
  </Languages>
</ImportExportXml>
""")


if __name__ == "__main__":
    d = build()
    write_solution(d)
    print("ok", len(json.dumps(d)))
