<script>
    import Messages from "./lib/Messages.svelte"
    import { job, running } from "./lib/job.svelte.js"
    import Sibyl from "./pages/Sibyl.svelte"
    import Aeneas from "./pages/Aeneas.svelte"
    import Anchises from "./pages/Anchises.svelte"
    import Tabula from "./pages/Tabula.svelte"

    // ---------- Pages ----------

    // Tabs
    const pages= [
        { name: "Sibyl", label: "search", page: Sibyl },
        { name: "Aeneas", label: "build", page: Aeneas },
        { name: "Anchises", label: "studies", page: Anchises },
        { name: "Tabula", label: "settings", page: Tabula },
    ]

    // The tab is kept in the address
    function from_address() {
        const asked= location.hash.slice(1).toLowerCase()
        return pages.find(tab => tab.name.toLowerCase()== asked) ?? pages[0]
    }

    // $state: when one of these changes, the parts of the page that use it are drawn again
    let here= $state(from_address())
    let server= $state(null)        // what /api/status answered
    let problem= $state("")

    // $derived: worked out again whenever `here` changes
    const Page= $derived(here.page)

    function go(tab) {
        location.hash= tab.name.toLowerCase()
    }

    // ---------- Server ----------

    fetch("/api/status")
        .then(answer => answer.json())
        .then(status => server= status)
        .catch(() => problem= "The server isn't answering. Is aeneid ui running?")

    // ---------- Light / dark ----------

    // A side picked with the switch is remembered by browser; until then the page follows the computer
    const saved= localStorage.getItem("theme")

    if (saved) {
        document.documentElement.dataset.theme= saved
    }

    function flip() {
        const root= document.documentElement
        const dark= root.dataset.theme
            ? root.dataset.theme== "dark"
            : !matchMedia("(prefers-color-scheme: light)").matches
        root.dataset.theme= dark ? "light" : "dark"
        localStorage.setItem("theme", root.dataset.theme)
    }
</script>

<svelte:window onhashchange={() => here= from_address()} />

<header class="top">
    <div class="brand">Aeneid</div>

    <nav>
        {#each pages as tab}
            <button class:here={here.name== tab.name} onclick={() => go(tab)}>
                <span class="name">{tab.name}</span>
                <span class="label">{tab.label}</span>
            </button>
        {/each}
    </nav>

    <div class="status">
        {#if running()}
            <span><span class="lamp"></span>{job.kind} {job.state}</span>
        {/if}
        {#if server}
            <span>v{server.version} · {server.settings}</span>
        {:else if problem}
            <span class="check">{problem}</span>
        {/if}
        <button onclick={flip}>light / dark</button>
    </div>
</header>

<main>
    <section class="work">
        <Page />
    </section>

    <Messages />
</main>

<style>
    /* ---------- Top bar: square tabs ---------- */

    .top {
        display: flex;
        align-items: stretch;
        border-bottom: 1px solid var(--rule);
        background: var(--panel);
    }

    .brand {
        font-family: var(--font-data);
        font-weight: 500;
        padding: 12px var(--gap);
        border-right: 1px solid var(--rule);
    }

    nav { display: flex; }

    /* Tabs are buttons */
    nav button {
        display: flex;
        flex-direction: column;
        justify-content: center;
        padding: 6px 20px;
        border: none;
        border-right: 1px solid var(--rule);
        border-bottom: 2px solid transparent;
        border-radius: 0;
        background: none;
        font-family: var(--font-text);
        text-align: left;
    }

    nav button .label { line-height: 1.1; }
    nav button.here { border-bottom-color: var(--signal); background: var(--raised); }
    nav button.here .name { color: var(--signal); }

    .name { font-weight: 600; font-size: var(--size); }

    .status {
        margin-left: auto;
        display: flex;
        align-items: center;
        gap: 14px;
        padding: 0 var(--gap);
        font-family: var(--font-data);
        font-size: var(--size-small);
    }

    /* ---------- Page and messages panel ---------- */

    main {
        display: grid;
        grid-template-columns: 1fr 340px;
        min-height: calc(100vh - 56px);
    }

    .work { padding: 24px; }

    h1 { font-size: 20px; font-weight: 600; margin: 0 0 4px; }

    .empty { padding: 10px var(--gap); margin: 0; }

    .lamp {
        display: inline-block;
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: var(--signal);
        margin-right: 6px;
    }
</style>