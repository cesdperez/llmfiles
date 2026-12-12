# Production endpoint

Only for a resolved `prod` endpoint. At stage 6 or 7, start a blocking manual job
only when it is a deploy job covered by this endpoint. Leave every other approval
to the user. Respect the repo's deployment gates and the stage 6 wait limits.

After merge and green base CI, run the repo's deploy jobs through staging and
production in order. On resume, check the deployed revision and job states first
so a completed deploy is never triggered twice. Check production health with the
repo's dashboards or smoke tests. Record revision, job links and health evidence
in the ledger. Block on failed or unknown health before Jira Done or cleanup.
