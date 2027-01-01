# Sharing a machine across active missions

Use one stable project ID and the same profile labels wherever the same engineers work. A profile represents one logical employee. Two profiles may use the same computing device. In that case, give both missions the same lower-case resource name and slot count. The following fragment belongs in an adaptive design that already declares these profiles.

```json
{
  "management": {
    "project_id": "audio",
    "roster": {"signals": "core", "validation": "core", "reporting": "core"},
    "resource": {"name": "lab_gpu", "slots": 1}
  }
}
```

The roster must include every routing profile. Without a resource entry, the project still admits at most one simultaneous engineering request for each profile. With a named resource, it also checks the shared limit across projects. Use 1 to 4 slots. Choose a common resource name for all work sharing the same physical limit. TeamWright does not discover hardware or infer identity from provider endpoints.

## How scheduling works

1. A mission dispatches a public assignment and starts its existing reservation clock.
2. The worker claims the project member and, if configured, a device slot. When all device slots are busy, the member is already working, or an active mission uses a different slot count, the new request is held.
3. Only after admission can the worker pick up the assignment and start its approved call. The shared locks cover provider generation and receipt handling. The local queue continues to track the assignment through independent verification.
4. The operating system releases the shared locks when the worker closes them or exits. An interrupted pickup remains spent under the original queue rules. A provider server may still be working after a client timeout.

During a hold, `aura supervise` reports `RESOURCE_BUSY` and asks the programme manager to check the resource. Inspect the original reservation before running the next wave. An unused ticket can still be picked up before it expires. A hold neither extends the lease nor authorises a retry. The hold describes contention at the instant of attempted admission. A later status read may show that ticket awaiting pickup.

## Operating boundaries

This is cooperative local scheduling for engineering requests on one trusted POSIX host. Cooperating processes must share the same effective user and local `/tmp` filesystem with working file locks. Independent hosts, isolated containers, other accounts, different labels, uncoordinated tools and older designs do not share these limits. Planning calls and external server workloads are outside this guard. There is no global fairness queue.

Empty files under `/tmp/teamwright-resources-<uid>` are normal. Their presence does not indicate active work. Leave this directory intact while workers are running. Change a slot count only after coordinating all missions that share the device.
