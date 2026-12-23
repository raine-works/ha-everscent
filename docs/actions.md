# Actions

Both actions manage schedules. `schedule_group_id` is an attribute of each [schedule switch](entities.md#switches). `device_id` is EverScent's own number for the diffuser, not Home Assistant's device id. To read it, paste this into Developer tools → Template, with your diffuser's power switch:

```jinja
{{ (device_attr('switch.my_diffuser_power', 'identifiers') | first)[1] }}
```

## everscent.set_schedule

Creates a schedule. Include `schedule_group_id` to update an existing one instead. The schedule is saved as enabled.

| Field | Required | Meaning |
| :--- | :--- | :--- |
| `device_id` | Yes | EverScent device id. |
| `schedule_group_id` | No | Update this schedule. Omit to create one. |
| `days` | Yes | Days it runs, 0 (Sunday) to 6 (Saturday). |
| `start_time` | Yes | Start of the window, `HH:MM`, 24 hour. |
| `end_time` | Yes | End of the window, `HH:MM`, 24 hour. |
| `standard_setting_id` | No | A built-in intensity preset. |
| `diffusing_seconds` | No | Custom setting: seconds of misting per cycle. |
| `pausing_seconds` | No | Custom setting: seconds paused between mists. |
| `concentration` | No | Custom setting: level 1 to 3. |

Give either `standard_setting_id`, or all of `diffusing_seconds`, `pausing_seconds` and `concentration`. A call with neither is refused; with both, the preset is used.

With a preset:

```yaml
action: everscent.set_schedule
data:
  device_id: 1864
  days: [1, 2, 3, 4, 5]
  start_time: "07:00"
  end_time: "22:00"
  standard_setting_id: 3
```

With a custom setting:

```yaml
action: everscent.set_schedule
data:
  device_id: 1864
  days: [0, 6]
  start_time: "09:00"
  end_time: "20:00"
  diffusing_seconds: 20
  pausing_seconds: 90
  concentration: 3
```

## everscent.delete_schedule

Deletes a schedule by its group id.

| Field | Required | Meaning |
| :--- | :--- | :--- |
| `schedule_group_id` | Yes | The schedule to delete. |

```yaml
action: everscent.delete_schedule
data:
  schedule_group_id: "cfd1535c-1604-43ff-a9ed-7eb3a188024a"
```

With more than one EverScent account, the schedule is deleted from the account it's on. If none of them has it, the action fails with "Unknown EverScent schedule group id".

After either action the integration refreshes its data. A new schedule's switch appears with that refresh.

The actions are registered when the integration loads and stay available while Home Assistant runs. With no EverScent account set up they fail with "No EverScent account is configured".
