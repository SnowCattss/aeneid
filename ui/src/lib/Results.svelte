<script>
    // Results table: sortable, filterable, showing at most SHOWN rows at once
    let { rows }= $props()

    // ---------- Constants ----------

    const SHOWN= 500
    const COLUMNS= [
        { key: "study", title: "Study" },
        { key: "confidence", title: "Confidence" },
        { key: "title", title: "Title" },
        { key: "source", title: "Source" },
        { key: "runs", title: "Runs", number: true },
        { key: "samples", title: "Samples", number: true },
        { key: "published", title: "Published" },
        { key: "pulled", title: "Pulled" },
    ]

    // ---------- What's shown ----------

    let sort_by= $state("")
    let rising= $state(true)
    let only= $state("all")
    let words= $state("")

    const kept= $derived(rows.filter(row => wanted(row)))
    const sorted= $derived(sort_by ? [...kept].sort(compare) : kept)

    // ---------- Helper Functions ----------

    function wanted(row) {
        if (only== "new" && row.pulled) return false
        if (only!== "all" && only!== "new" && row.confidence!== only) return false

        const text= words.trim().toLowerCase()
        return !text || `${row.study} ${row.title}`.toLowerCase().includes(text)
    }

    function compare(one, other) {
        const a= one[sort_by] ?? ""
        const b= other[sort_by] ?? ""
        const order= typeof a== "number" && typeof b== "number" ? a - b : String(a).localeCompare(String(b))
        return rising ? order : -order
    }

    function sort(key) {
        rising= sort_by== key ? !rising : true
        sort_by= key
    }
</script>

<div class="tools">
    <select bind:value={only}>
        <option value="all">All studies</option>
        <option value="sure">Sure</option>
        <option value="check">To check</option>
        <option value="controlled access">Controlled access</option>
        <option value="new">Not pulled yet</option>
    </select>
    <input bind:value={words} placeholder="Study or title" />
    <span class="count">
        {sorted.length.toLocaleString()} of {rows.length.toLocaleString()}
        {#if sorted.length > SHOWN}(the first {SHOWN} shown){/if}
    </span>
</div>

<table>
    <thead>
        <tr>
            {#each COLUMNS as column}
                <th class:number={column.number} onclick={() => sort(column.key)}>
                    {column.title}{#if sort_by== column.key}{rising ? " ↑" : " ↓"}{/if}
                </th>
            {/each}
        </tr>
    </thead>
    <tbody>
        {#each sorted.slice(0, SHOWN) as row (row.study)}
            <tr>
                <td>
                    {#if row.link}<a href={row.link} target="_blank" rel="noreferrer">{row.study}</a>{:else}{row.study}{/if}
                </td>
                <td class={row.confidence== "sure" ? "sure" : row.confidence== "check" ? "check" : "dim"}>{row.confidence}</td>
                <td class="title">
                    {row.title}
                    {#if row.confidence== "check"}
                        {#each row.reasons as reason}<div class="reason">{reason}</div>{/each}
                    {/if}
                </td>
                <td>{row.source}</td>
                <td class="number">{row.runs || ""}</td>
                <td class="number">{row.samples || ""}</td>
                <td>{row.published}</td>
                <td>{row.pulled ? "yes" : ""}</td>
            </tr>
        {/each}
    </tbody>
</table>

<style>
    .tools { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
    .tools input { width: 220px; }
    .count { font-family: var(--font-data); font-size: var(--size-small); color: var(--dim); }

    table { width: 100%; border-collapse: collapse; font-size: var(--size-small); }

    th {
        text-align: left;
        font-weight: 400;
        color: var(--dim);
        border-bottom: 1px solid var(--dim);
        padding: 0 10px;
        height: var(--row);
        cursor: pointer;
        white-space: nowrap;
        user-select: none;
    }

    th:hover { color: var(--text); }

    td { padding: 6px 10px; border-bottom: 1px solid var(--rule); vertical-align: top; white-space: nowrap; }
    tr:hover td { background: var(--signal-soft); }

    .number { text-align: right; }
    .title { font-family: var(--font-text); font-size: var(--size); white-space: normal; }
    .reason { color: var(--dim); font-size: var(--size-small); }
    .dim { color: var(--dim); }

    a { color: var(--text); text-decoration-color: var(--rule); text-underline-offset: 3px; }
    a:hover { color: var(--signal); }
</style>