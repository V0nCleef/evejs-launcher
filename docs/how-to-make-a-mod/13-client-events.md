# 13. React to client start and exit

[Start here](00-start-here.md)

## What the player sees

`launch_result` reports process creation, not login. If the launcher stays open, `client_exit` can report the same process ending. An unknown exit code is `null`. A failed spawn has no exit event.

![Demo screenshot — open to enlarge](images/event-started.png)

[Open full-size image](images/event-started.png)

![Demo screenshot — open to enlarge](images/event-exited.png)

[Open full-size image](images/event-exited.png)

## What you declare

Add either or both names to `launcherApi.capabilities`. Match `request.event` records by `launchId`. Each callback has 30 seconds. Missed events are never replayed, so keep recovery independent of these notifications.

![Demo screenshot — open to enlarge](images/event-started.png)

[Open full-size image](images/event-started.png)

## Example result

A started process followed by exit code `0` gives your helper two matched events. A failed spawn reports an exception type, not credentials or a command line. [8. Add a helper when needed](08-helper-intro.md).

![Demo screenshot — open to enlarge](images/event-started.png)

[Open full-size image](images/event-started.png)

![Demo screenshot — open to enlarge](images/event-exited.png)

[Open full-size image](images/event-exited.png)

![Demo screenshot — open to enlarge](images/event-failed.png)

[Open full-size image](images/event-failed.png)

---

## Code examples

```json
"capabilities": ["launch_result", "client_exit"]
```

```json
{
  "launchId": "8e4a4b99-20cb-4146-93cc-660c46ce4d0d",
  "status": "exited",
  "pid": 4120,
  "exitCode": null,
  "errorType": ""
}
```
