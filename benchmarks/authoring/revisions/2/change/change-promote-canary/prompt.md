Version `1.5.0` of the process `report-results` has been released; it is the final version of the candidate `1.5.0-rc.2` that has been running on the channel `canary` of production. It sends its reports by e-mail, which production does not allow yet, and a new group reviews its reports. Change the environment `prod` (`environments/prod.yaml`):

- The channel `stable` of `report-results` points to `1.5.0`, and the channel `canary` is removed.
- Allow the effect of sending a message, in addition to the effects already allowed.
- Add the group `qa-reviewers` to the principals.
- Nothing else changes.
