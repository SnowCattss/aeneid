<script>
    import Heading from "../lib/Heading.svelte"
    import { running } from "../lib/job.svelte.js"
    import { form, title_of } from "../lib/search.svelte.js"
    
    // ---------- Constants -----------

    const GROUPS = [
        { title: "Folders", keys: ["tsv_dir", "workbook"]},
        { title: "When assay or organism is left empty", keys: ["assays", "organisms", "single_cell"] },
        { title: "Limits", keys: ["search_limit", "run_search_limit"] },
        { title: "NCBI", keys: ["ncbi_email"] },
    ]

    const NAMES= {
        tsv_dir: "Metadata folder",
        workbook: "Workbook",
        assays: "Assays",
        organisms: "Organisms",
        single_cell: "Keep single-cell runs",
        search_limit: "Ask before a GEO net of more studies than",
        run_search_limit: "Ask before a run search of more runs than",
        ncbi_email: "Email sent with NCBI requests",
    }

    // ---------- State ----------

    let saved= $state(null)
    let edits= $state(null)
    let message= $state("")
    let problem= $state("")

    load()

    const changed= $derived(edits ? changes() : {})
    const count= $derived(Object.keys(changed).filter(key => key!== "search").length + Object.keys(changed.search ?? {}).length)

    // ---------- Main Functions ----------

    async function load() {
        const answer= await fetch("/api/settings")
        take(await answer.json())
    }

    async function save(event) {
        event.preventDefault()
        problem= ""
        message= ""

        const answer= await fetch("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" },
                                                     body: JSON.stringify(changed) })
        const reply= await answer.json()

        if (!answer.ok) {
            problem= reply.error
            return
        }

        take(reply)
        form.loaded= false
        message= `Saved ${reply.path} at ${new Date().toLocaleTimeString()}`
    }

    // ---------- Helper Functions ----------

    function take(current) {
        saved= current
        edits= { search: {}, values: {} }

        for (const [category, values] of Object.entries(current.search)) {
            edits.search[category]= values.join(", ")
        }

        for (const [key, value] of Object.entries(current.values)) {
            edits.values[key]= Array.isArray(value) ? value.join(", ") : value
        }
    }

    function listed(text) {
        return String(text).split(",").map(value => value.trim()).filter(value => value)
    }


    function changes() {
        const asked= {}
        const search= {}

        for (const category in edits.search) {
            const values= listed(edits.search[category])

            if (values.join("|")!== saved.search[category].join("|")) {
                search[category]= values
            }
        }

        if (Object.keys(search).length) {
            asked.search= search
        }

        for (const key in edits.values) {
            const was= saved.values[key]
            const now= Array.isArray(was) ? listed(edits.values[key]) : edits.values[key]

            if (JSON.stringify(now)!== JSON.stringify(was)) {
                asked[key]= now
            }
        }

        return asked
    }
</script>


<Heading name="Tabula" latin="Fata viam invenient" meaning="The fates will find a way" />

{#if edits}
    <form onsubmit={save}>
        <p class="file">
            {saved.path}
            {#if !saved.exists}<span class="note">doesn't exist yet. Saving makes it, with only what you change.</span>{/if}
        </p>

        <fieldset>
            <legend>Search</legend>
            <div class="fields">
                {#each Object.keys(edits.search) as category}
                    <label>
                        <span class="label">{title_of(category)}</span>
                        <input bind:value={edits.search[category]} />
                    </label>
                {/each}
            </div>
        </fieldset>

        {#each GROUPS as group}
            <fieldset>
                <legend>{group.title}</legend>
                <div class="fields">
                    {#each group.keys as key}
                        {#if typeof saved.values[key]== "boolean"}
                            <label class="yes-no">
                                <input type="checkbox" bind:checked={edits.values[key]} />
                                {NAMES[key]}
                            </label>
                        {:else if typeof saved.values[key]== "number"}
                            <label>
                                <span class="label">{NAMES[key]}</span>
                                <input type="number" min="1" bind:value={edits.values[key]} />
                            </label>
                        {:else}
                            <label>
                                <span class="label">{NAMES[key]}</span>
                                <input bind:value={edits.values[key]} />
                            </label>
                        {/if}
                    {/each}
                </div>
            </fieldset>
        {/each}

        <p class="note">Fields, synonyms, the NCBI API key and the rest are changed in settings.yaml itself.</p>

        <div class="actions">
            <button class="go" type="submit" disabled={!count || running()}>
                {count ? `Save ${count} ${count== 1 ? "change" : "changes"}` : "No changes"}
            </button>
            {#if count}<button type="button" onclick={() => take(saved)}>Undo</button>{/if}
            {#if message}<span class="sure">{message}</span>{/if}
            {#if problem}<span class="check">{problem}</span>{/if}
        </div>
    </form>
{/if}

<style>
    .file { font-family: var(--font-data); font-size: var(--size-small); margin: 0 0 20px; }
    .file .note { font-family: var(--font-text); margin-left: 6px; }

    fieldset {
        border: none;
        border-top: 1px solid var(--rule);
        padding: 14px 0 20px;
        margin: 0;
    }

    legend { font-weight: 600; padding: 0 10px 0 0; }

    .fields {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
        gap: var(--gap);
    }

    label { display: flex; flex-direction: column; gap: 4px; }
    .yes-no { flex-direction: row; align-items: center; gap: 6px; align-self: end; padding-bottom: 8px; }

    .actions { display: flex; align-items: center; gap: 12px; font-size: var(--size-small); }
</style>