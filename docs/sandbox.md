# Testing against a sandbox deployment

A deployment started in sandbox mode serves synthetic data and adds the
`sandbox` namespace, so an integration can be exercised end to end without touching real
records. These routes exist on sandbox deployments only; on any other server they
answer 404 (`NotFoundError`). `rp.me()` on a sandbox deployment carries an extra
`sandbox` value with the run limits; it is not a typed field, so read it as
`rp.me().sandbox`.

```python
from allocations_rp_api_sdk import Client

with Client(base_url="https://sandbox.example.org", site="my-site", api_key="...") as rp:
    scenario = rp.sandbox.scenarios.list().data[0]           # the catalog
    run = rp.sandbox.runs.create(scenario=scenario.name, seed=1)
    for step in run.steps:
        print(step.number, step.state, step.expect, step.wait_for)

    # do the RP's work with the normal API, guided by each step's hints
    for task in rp.tasks.unmapped_users.drain():
        rp.users.maps.create(task.person_id, rp_person_id=f"local-{task.person_id}")

    run = rp.sandbox.runs.advance(run.run.id)                # force=True skips the wait
    rp.sandbox.runs.add_event(run.run.id, event="...")       # see sandbox.events.list()
    rp.sandbox.runs.delete(run.run.id)                       # or delete_all()
```

`sandbox.events.list()` lists the event kinds a custom scenario or `add_event` can
play. Runs are limited per site (`too_many_runs`, 409) and by size
(`scenario_too_large`, 422; an oversized body is 413), and expire. Delete the
runs a test creates.

A run's `cast` decides who the people its steps create are. It maps a person's
alias, or `*` for everyone else, to a persona name or a persona dict.
`sandbox.scenarios.get(name)` lists a scenario's aliases in `person_aliases`.
`sandbox.personas.list()` lists your site's saved personas and the presets.
`sandbox.personas.save(name, ...)` creates or replaces one, and
`sandbox.personas.delete(name)` removes it. A run keeps its own copy of each
persona, so a later save does not change it.

```python
rp.sandbox.personas.save("abroad", country_of_residence="9IR", citizenships=["9IR"])
rp.sandbox.runs.create(scenario="new_project", cast={"*": "abroad"})
```

To run the SDK's opt-in integration tests against one:

```sh
RP_API_INTEGRATION=1 RP_API_URL=... RP_API_SITE=... RP_API_KEY=... uv run pytest tests/integration
```
