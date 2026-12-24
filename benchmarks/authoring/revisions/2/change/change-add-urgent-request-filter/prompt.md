The partner portal publishes the requests of partner clinics on the topic `partners.requests.submitted`, where the trigger `partner-submissions` (`triggers/partner-submissions.yaml`) picks them up. The process it starts, `urgent-request`, now also needs the priority of the request, and is meant for urgent requests only. Change the trigger:

- Add a filter: a request starts a run only when its priority is `urgent` or `stat`. A request may leave its priority out; such a request is routine.
- Add the member `priority` to the input of the run: the priority of the request, or `routine` when the request leaves it out.
- Nothing else changes.
