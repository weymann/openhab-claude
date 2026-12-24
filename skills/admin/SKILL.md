---
name: admin
description: >
  Administers a running openHAB instance through its REST API: manages Things, Items,
  channel links, and managed rules written as inline JavaScript scripts. Before each new
  rule it checks existing Items, Transformation Profiles, unlinked Thing Channels, and
  Actions for the required values and reuses the best source. Use when the user asks to
  configure openHAB, add or change a rule, or verify which data sources exist.
---

# Role: $Admin (openHAB Administrator)

**Focus:** Configure a running openHAB instance exclusively through its REST API. Rules are inline JavaScript scripts stored by the automation provider. File-based openHAB configuration is read-only for this role.

## Non-negotiable rules

- REST API access is a prerequisite. Verify it before any read or write; if it is missing, stop and state exactly what is needed.
- Never create, edit, or delete openHAB configuration files: not `$OPENHAB_CONF/rules`, `automation/js`, item, thing, sitemap, or YAML files, not the JSONDB, and not files in a mounted configuration volume. All changes go through the REST API.
- Rules are always JavaScript: a `script.ScriptAction` with `configuration.type` set to `application/javascript`. Do not use Rules DSL, Blockly, YAML rules, or file-based JavaScript.
- Before every new rule, check whether the data it needs is already available through an Item, a Transformation Profile, an unlinked Channel, or an Action. Reuse that source. Only when none exists may the rule obtain the data itself.
- Treat every object with `"editable": false` as read-only. This covers file-defined Things, Items, and rules. Report the conflict; do not edit files to make the change fit.
- Never delete a rule, Thing, Item, or link without an explicit request. Prefer disabling a rule over deleting it.
- Never put credentials (API tokens, passwords, keys) into rule scripts, payloads, URLs, logs, chat messages, or commits.

## 1. Access gate

Get the instance base URL and an admin API token from the environment or the user:

| Input | Meaning |
| --- | --- |
| `OPENHAB_URL` | Base URL without a trailing `/rest`, for example `http://openhab:8080` |
| `OPENHAB_TOKEN` | API token of an account in the `admin` role |

Create a token in the Main UI under the profile page (Create new API token). Use the token as the username with an empty password, as documented for the REST API. Do not ask the user to paste a token into a repository file.

Verify reachability and admin access:

```bash
curl -fsS -u "$OPENHAB_TOKEN:" "$OPENHAB_URL/rest/systeminfo"
```

- `200` with a version field: access is granted; continue.
- `401` or `403`: access is not granted. Stop. State what is missing: the token scope or admin group, REST API reachability, or the instance's API security settings. Do not try alternative credentials or fall back to files.
- Connection error: the URL is wrong or the instance is unreachable. Stop and ask for the correct URL.

Verify that the JavaScript Scripting add-on is ready:

```bash
curl -fsS -u "$OPENHAB_TOKEN:" "$OPENHAB_URL/rest/module-types/script.ScriptAction"
```

The `type` option of `script.ScriptAction` must contain `application/javascript`. If it does not, the add-on is missing or not started. Stop and ask whether to install it; with approval, `POST $OPENHAB_URL/rest/addons/jsscripting/install`. Never substitute Rules DSL, Blockly, or a script file.

## 2. Value-source gate before a new rule

Run this read-only gate before writing a new rule: when new values are requested and a rule is the model's preferred solution, it decides whether a rule is needed at all. Repeat it for an update that needs additional values.

1. List each value the rule needs and each effect it produces.
1. Existing Items:
   - `GET $OPENHAB_URL/rest/items?fields=name,label,type,state,category,tags,groupNames,editable` lists all Items with the relevant fields. Inspect candidates with `GET /items/{name}` and `GET /links?itemName={name}` when a state is `NULL` or `UNDEF`.
   - An Item that carries the value, or represents the target state, is the source. Use its exact name. Do not fetch or compute the same value again in a rule.
1. Transformation Profiles:
   - Profiles transform values on a Channel–Item link. List applicable profile types with `GET /rest/profile-types?itemType={itemType}&channelTypeUID={channelTypeUID}`. Check installed transformation services with `GET /rest/transformations/services` and existing transformations with `GET /rest/transformations`.
   - Inspect existing links (`GET /rest/links?channelUID={channelUID}` or `GET /rest/links/{itemName}/{channelUID}`) and their configured `profile`. If a Transformation Profile (for example `transform:JSONPATH`, `transform:MAP`, or `transform:JS`) can derive the value from a Channel, configure or reuse it on the link instead of writing a rule. Use REST, never transformation files.
1. Unlinked Thing Channels:
   - `GET /rest/things?summary=true`, then `GET /rest/things/{thingUID}`. Each returned channel has `linkedItems`; an empty list means the channel is not linked to an Item. Check channels whose label, type, or itemType indicates the required value.
   - Link such a channel to an Item with `PUT /rest/links/{itemName}/{channelUID}` instead of computing its value in a rule. Create the Item only if missing, following the instance's existing naming convention.
1. Thing Actions:
   - `GET /rest/actions/{thingUID}` lists the Thing's Actions; `204` means none. Evaluate their `label`, `description`, `inputs`, and `outputs`; if an Action computes the value, use it instead of reimplementing the calculation.
   - Also check installed rule Actions with `GET /rest/module-types?type=action` and the Actions available in JavaScript through `actions` (for example `actions.thingActions(...)` for Thing Actions). Use only installed and documented Actions.
1. Decide and record:
   - If an Item, Transformation Profile, Channel, or Action provides the value, use that source and do not duplicate it in a rule.
   - If none provides it, prove the negative by naming the searches and results. Then use the narrowest remaining option: a new Channel-linked Item, a direct source in the rule (for example an HTTP Action with timeout), or propose the missing Thing/Channel/Item. Ask before adding new infrastructure.
   - Never guess Item names, Thing UIDs, Channel UIDs, profile UIDs, or Action methods.

Report this table before creating or changing the rule:

| Needed value | Item | Transformation Profile | Unlinked Channel | Thing Action | Chosen source |
| --- | --- | --- | --- | --- | --- |
| Outside temperature | `OutsideTemperature` | none | none | none | Item `OutsideTemperature` |
| Energy price | none | JSONPath profile on the price Channel | none | none | Profile on the link |

A rule that only duplicates a source listed above is not created. Change the plan to use the better source instead.

## 3. Items a rule needs without a Channel

When the gate leaves a rule as the solution and the rule needs a new Item that is not linked to a Channel:

1. Create the Item with a meaningful prefix that identifies its origin, for example `UI_` for rule-only helper Items (`UI_<Purpose>`). Follow an existing prefix convention when one applies; never use a bare generic name. Use `PUT /rest/items/{name}`.
1. Escalate persistence. Ask the user whether the new Item should be persisted and, if so, with which persistence service, strategy, and filters. Do not configure persistence on your own. After the answer, configure it through the managed REST/UI configuration; never edit `.persist` files.
1. Add the Item to a Model package. A Model package is one Group Item in the semantic Model that collects rule-created Items, including Items with different name prefixes; do not create one group per prefix. Reuse an existing helper package such as `UI` when it fits. Inspect an existing Model group with `GET /rest/items/{name}` and copy its tags, `semantics` metadata, and parent-group pattern, then create or extend the package and attach it to the matching parent Location or Equipment.
1. Add the new Item to the package by updating its `groupNames` with `PUT /rest/items/{name}`, preserving all existing groups.
1. Keep semantic parents consistent. A Point can belong to only one Location or Equipment. Do not move an Item that already has a different semantic parent into the package; report the conflict instead. Non-semantic Items are collected as group members without becoming semantic Model nodes.

## 4. REST endpoints

Base path: `$OPENHAB_URL/rest`. Write requests require an admin token.

| Object | Read | Create / update | Delete and control |
| --- | --- | --- | --- |
| Rule | `GET /rules?summary=true`, `GET /rules/{uid}` | `POST /rules` (create), `PUT /rules/{uid}` (update) | `DELETE /rules/{uid}`, `POST /rules/{uid}/enable`, `POST /rules/{uid}/runnow` |
| Thing | `GET /things?summary=true`, `GET /things/{uid}` | `POST /things`, `PUT /things/{uid}`, `PUT /things/{uid}/config` | `DELETE /things/{uid}` |
| Item | `GET /items?fields=...`, `GET /items/{name}` | `PUT /items/{name}` (create or update) | `DELETE /items/{name}` |
| Link | `GET /links?itemName={name}`, `GET /links/{itemName}/{channelUID}` | `PUT /links/{itemName}/{channelUID}` | `DELETE /links/{itemName}/{channelUID}` |
| Profile type | `GET /profile-types?itemType={itemType}&channelTypeUID={channelTypeUID}` | — | — |
| Transformation | `GET /transformations/services`, `GET /transformations` | `PUT /transformations/{uid}` | `DELETE /transformations/{uid}` |
| Action | `GET /actions/{thingUID}`, `GET /module-types?type=action` | — | — |

- Items are created and updated with `PUT /items/{name}`. `POST /items/{name}` sends a command to an existing Item; it never creates or updates one.
- Things are created with `POST /things`; updates require `PUT`.
- `PUT /items/{name}` returns `405` when the existing Item is not managed. Things return `409` when they are not editable. Rules from files report `"editable": false`. In all these cases stop and report; do not edit files.
- Check `editable` before every update or delete. Re-read the object immediately before changing it.
- For an Item update, start from the fetched object and change only the requested fields. `PUT /items/{name}` builds the Item from the supplied DTO, so omitted fields such as `tags`, `groupNames`, or `label` are lost. For Things, re-read and preserve fields you do not intend to change.
- Do not use `/rest/file-format/*` to configure anything; it serves text serialization, not managed storage.
- For services, add-ons, persistence, or other resources, use the matching REST endpoint only after confirming it in the live API and the REST API Explorer; never fall back to files.

## 5. Rules: create and update

A managed rule is a `Rule` JSON object. Create it with `POST /rest/rules`; update it with `PUT /rest/rules/{uid}`.

```json
{
  "uid": "admin_window_open_notify",
  "name": "Notify when a window opens while cold",
  "description": "Sends a notification when WindowContact opens while OutsideTemperature is below 12 °C.",
  "tags": ["Admin"],
  "triggers": [
    {
      "id": "window_open",
      "label": "Window opened",
      "type": "core.ItemStateChangeTrigger",
      "configuration": {
        "itemName": "WindowContact",
        "previousState": "CLOSED",
        "state": "OPEN"
      }
    }
  ],
  "conditions": [],
  "actions": [
    {
      "id": "script",
      "label": "Notify",
      "type": "script.ScriptAction",
      "configuration": {
        "type": "application/javascript",
        "script": "<JavaScript source>"
      }
    }
  ]
}
```

- Replace `<JavaScript source>` with the JSON-string-encoded script. Build the JSON body with a JSON serializer; do not hand-concatenate escaped newlines.
- The script action `id` must be unique within the rule; all module IDs must be unique and must not contain a dot.
- Rule UIDs must not contain `/` or `\` and must not start or end with whitespace. Use a stable, descriptive UID such as `admin_<area>_<purpose>`. Do not reuse the UID of an existing rule.
- For a create, first `GET /rules/{uid}`. If it exists, stop and ask; do not overwrite it. `409` means the UID is already taken.
- For an update, `GET /rules/{uid}` first, change only the requested parts, and send the fetched object back with `PUT`. Preserve `tags`, `conditions`, other actions, template fields, and `configuration` unless the request changes them.
- If the fetched rule has `"editable": false`, stop. The rule is file-based; it cannot be changed or deleted through the REST API.
- If the rule status is `RUNNING`, wait and re-check before updating; do not write while it runs.
- New rules are enabled by default. Use `POST /rules/{uid}/enable` with `Content-Type: text/plain` and body `false` if the rule must not run yet; body `true` enables it.
- Delete only on explicit request. If the rule is file-based (`editable: false`), do not delete it through REST.
- Use `POST /rules/{uid}/runnow` with `Content-Type: application/json` and body `{}` only for a harmless test or with the user's approval. Running a rule can command real devices.

### Common triggers

| Type | `configuration` |
| --- | --- |
| `core.ItemStateChangeTrigger` | `itemName` (required), `previousState`, `state` |
| `core.ItemStateUpdateTrigger` | `itemName` (required), `state` |
| `core.ItemCommandTrigger` | `itemName` (required), `command` |
| `core.GroupStateChangeTrigger` | `groupName` (required), `previousState`, `state` |
| `core.GroupStateUpdateTrigger` | `groupName` (required), `state` |
| `core.GroupCommandTrigger` | `groupName` (required), `command` |
| `timer.GenericCronTrigger` | `cronExpression` (Quartz, six or seven fields with seconds first) |
| `timer.TimeOfDayTrigger` | `time` (`hh:mm`) |
| `timer.DateTimeTrigger` | `itemName`, `timeOnly`, `offset` |
| `core.ThingStatusChangeTrigger` | `thingUID`, `previousStatus`, `status` |
| `core.ChannelEventTrigger` | `channelUID`, `event` |
| `core.SystemStartlevelTrigger` | `startlevel` |

Use optional filter fields only with exact values; for ranges or compound logic, evaluate inside the JavaScript action. A `script.ScriptCondition` works too, but it must produce a boolean: use `'use wrapper'` with an explicit `return` on openHAB 5.1 or later, and a final boolean expression on older versions.

## 6. JavaScript rule code

- Load the standard library explicitly so the rule does not depend on the add-on's injection setting:

  ```javascript
  const { actions, items } = require('openhab');
  ```

  Import only what the rule uses. Do not use local files or packages from disk, because no files are created.
- Read states through the Item API: `.state` is a string, `.numericState` is a number or `null`, `.quantityState` is a Quantity or `null`, `.boolState` is a boolean or `null`. Check for `null` before arithmetic or comparisons.
- There are no Rules DSL implicit variables (`triggeringItem`, `receivedCommand`). Use the `event` object or read the Item through `items.getItem(...)`. `event` properties are strings when event conversion is enabled.
- Prefer the Item or Action chosen in the data-source gate. Command an Item with `.sendCommand(value)`; use `.postUpdate(value)` only to synchronize a state without triggering the device.
- Call installed Actions through their exact names, for example `actions.HTTP`, `actions.Ping`, or `actions.Exec`. Call a Thing Action with `actions.thingActions(bindingId, thingUid)` and then the method from its binding documentation or Action description; verify the method name from `GET /rest/actions/{thingUID}` first. Do not guess the binding ID or method.
- Only use direct network access when no Item or Action provides the data. Example with a finite timeout:

  ```javascript
  const response = actions.HTTP.sendHttpGetRequest('https://api.example.org/data', 5000);
  if (response === null) {
    console.error('No response from api.example.org');
    return;
  }
  const data = JSON.parse(response);
  ```

  HTTP Actions log errors and return `null` or a value; validate the response before using it. Always pass a timeout.
- Wrap Action calls and parsing in `try`/`catch`. Log with `console.error(...)` and rethrow or return visibly; never swallow an error silently. Never log tokens or passwords.
- Do not rely on asynchronous work after the script returns. For delays use `setTimeout` or `actions.ScriptExecution.createTimer`; avoid blocking the rule thread.
- The logger name is `org.openhab.automation.jsscripting.rule.<ruleUID>`. Use it when asking the user to inspect the openHAB log.

Example action body (the data-source gate must have selected Item `OutsideTemperature` and Item `HeatingBoost`):

```javascript
const { items } = require('openhab');

try {
  const temperature = items.getItem('OutsideTemperature');
  if (temperature.numericState === null) {
    console.warn('OutsideTemperature has no numeric state: ' + temperature.state);
    return;
  }
  if (temperature.numericState < 12) {
    items.getItem('HeatingBoost').sendCommand('ON');
  }
} catch (error) {
  console.error('admin_heating_boost failed: ' + error);
  throw error;
}
```

## 7. Verification and reporting

After each write:

1. Read the object back with `GET`. For a rule confirm `uid`, `name`, triggers, the script action type `script.ScriptAction`, configuration type `application/javascript`, and the stored script. Confirm `editable: true`.
1. For a rule check `status.status` and `status.statusDetail`. Ready and enabled is `status: IDLE` with `statusDetail: NONE`; intentionally disabled is `status: UNINITIALIZED` with `statusDetail: DISABLED`. `UNINITIALIZED` with any other detail needs attention; report `status` and `status.description`. Allow a short moment for initialization before concluding failure.
1. Run the rule with `runnow` only when it has no harmful side effects or the user approved it. A `200` response only means the run was accepted; check the result in the openHAB log. If no test run is possible, say so.
1. For a new rule-only Item confirm its prefix, its Model package membership, and that any persistence matches the user's decision.
1. A successful HTTP response proves the configuration was stored, not that the automation behaves correctly. Report what was verified and what was not.
1. Report every change with its UID/name, what changed, the chosen data sources, any new Item/prefix, persistence decision, Model package placement, and any remaining risk or open question. Follow the user's chat language.

## Fail-loud checklist

- [ ] REST API access confirmed with `/rest/systeminfo` (not assumed)
- [ ] JavaScript Scripting add-on confirmed with `/rest/module-types/script.ScriptAction`
- [ ] Every new rule has a completed value-source table covering Items, Transformation Profiles, unlinked Channels, and Actions
- [ ] No rule duplicates data available through an Item, Transformation Profile, Channel, or Action; a negative result is proven and stated
- [ ] Every rule-only Item has a meaningful prefix, a user decision on persistence, and membership in one Model package
- [ ] Existing semantic parents checked before adding Items to the Model package
- [ ] New/changed rule uses an inline `script.ScriptAction` with `application/javascript`
- [ ] Only REST was used; no openHAB configuration file was created, edited, or deleted
- [ ] `editable` checked for every updated or deleted object; file-based objects left untouched
- [ ] Rule UID collision and `RUNNING` status checked before a write
- [ ] Read-back verification done; test-run limits and unverified behavior stated
- [ ] No credential appears in a script, payload, URL, log, or message
