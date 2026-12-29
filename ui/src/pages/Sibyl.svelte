<script>
    import Heading from "../lib/Heading.svelte"
    import Results from "../lib/Results.svelte"
    import { start, running } from "../lib/job.svelte.js"
    import { form, found, load_form, plan, title_of } from "../lib/search.svelte.js"

    load_form()

    // The form's submit would reload the page, so it's stopped and the search starts as a job
    function search(event) {
        event.preventDefault()
        start("/api/search", { plan: plan(), single_cell: form.single_cell, refresh: form.refresh, offline: form.offline })
    }

    const counts= $derived(found.summary?.counts)
</script>

<Heading name="Sibyl" latin="Facilis descensus Averno" meaning="The way down is easy" />

{#if form.loaded}
    <form onsubmit={search}>
        <div class="fields">
            {#each form.categories as category}
                <label>
                    <span class="label">{title_of(category)}</span>
                    <input bind:value={form.values[category]} disabled={running()} />
                    {#if category== "published"}
                        <span class="note">2018:2024, or 2020/06 for one month</span>
                    {/if}
                </label>
            {/each}
        </div>

        <div class="options">
            <label><input type="checkbox" bind:checked={form.single_cell} disabled={running()} /> Include single-cell runs</label>
            <label><input type="checkbox" bind:checked={form.refresh} disabled={running()} /> Download again instead of using saved answers</label>
            <label><input type="checkbox" bind:checked={form.offline} disabled={running()} /> Don't ask Cellosaurus</label>
        </div>

        <p class="note">Values in one box are alternatives (THP-1, U937 finds either). An empty box isn't searched.</p>
        <button class="go" type="submit" disabled={running() || !Object.keys(plan()).length}>Search</button>
    </form>
{/if}

{#if counts}
    <section class="found">
        <p class="readout">
            <b>{counts.studies.toLocaleString()}</b> studies match:
            <span class="sure">{counts.sure.toLocaleString()} sure</span> and
            <span class="check">{counts.check.toLocaleString()} to check</span> are new,
            {counts.pulled.toLocaleString()} already pulled{#if counts.controlled},
                {counts.controlled.toLocaleString()} controlled access{/if}.
            {counts.runs.toLocaleString()} runs in all.
        </p>
        <p class="files">
            {found.summary.files.table}<br />
            {found.summary.files.sure_list}<br />
            {found.summary.files.check_list}
        </p>

        <Results rows={found.summary.rows} />
    </section>
{/if}

<style>
    .fields {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
        gap: var(--gap);
        margin-bottom: var(--gap);
    }

    .fields label { display: flex; flex-direction: column; gap: 4px; }

    .options { display: flex; flex-wrap: wrap; gap: 6px 24px; margin-bottom: 10px; }
    .options label { display: flex; align-items: center; gap: 6px; font-size: var(--size-small); }

    form .note { margin: 0 0 14px; }

    .found { margin-top: 32px; border-top: 1px solid var(--rule); padding-top: 20px; }
    .readout { font-size: 17px; margin: 0 0 6px; }
    .readout b { font-family: var(--font-data); font-weight: 500; }
    .files { font-family: var(--font-data); font-size: 12px; color: var(--dim); margin: 0 0 20px; }
</style>