<script>
    // ---------- Pages ----------

    // Each tab: its name, and the plain word under it
    const pages= [
        { name: "Sibyl", label: "search" },
        { name: "Aeneas", label: "build" },
        { name: "Anchises", label: "studies" },
        { name: "Tabula", label: "settings" },
    ]

    // $state: when one of these changes, the parts of the page that use it are drawn again
    let here= $state("Sibyl")
    let server= $state(null)        // what /api/status answered
    let problem= $state("")

    // ---------- Server ----------

    fetch("/api/status")
        .then(answer => answer.json())
        .then(status => server= status)
        .catch(() => problem= "The server isn't answering. Is aeneid ui running?")

    // ---------- Light / dark ----------

    // Until the switch is used, the page follows the computer's setting
    function flip() {
        const root= document.documentElement
        const dark= root.dataset.theme
            ? root.dataset.theme== "dark"
            : !matchMedia("(prefers-color-scheme: light)").matches
        root.dataset.theme= dark ? "light" : "dark"
    }
</script>

<header class="top">
    <div class="brand">AENEID</div>

    <nav>
        {#each pages as page}
            <button class:here={here== page.name} onclick={() => here= page.name}>
                <span class="name">{page.name}</span>
                <span class="label">{page.label}</span>
            </button>
        {/each}
    </nav>

    <div class="status">
        {#if server}
            <span>v{server.version} · {server.settings}</span>
        {:else if problem}
            <span class="check">{problem}</span>
        {:else}
            <span class="label">connecting...</span>
        {/if}
        <button onclick={flip}>light / dark</button>
    </div>
</header>

<main>
    <section class="work">
        <h1>{here}</h1>
        <p class="note">Work in progress</p>
    </section>

    <aside class="side">
        <h2>messages</h2>
        <p class="note empty">Messages from a search or build show here.</p>
    </aside>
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
        letter-spacing: 0.08em;
        padding: 12px var(--gap);
        border-right: 1px solid var(--rule);
    }

    nav { display: flex; }

    /* The tabs are buttons, but square and flat, unlike the buttons on the pages */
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
        text-align: left;
    }

    nav button .label { line-height: 1.1; }
    nav button.here { border-bottom-color: var(--signal); background: var(--raised); }
    nav button.here .name { color: var(--signal); }

    .name { font-family: var(--font-data); font-weight: 500; font-size: var(--size); }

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

    .side {
        border-left: 1px solid var(--rule);
        background: var(--panel);
    }

    .side h2 {
        font-family: var(--font-data);
        font-size: var(--size-small);
        font-weight: 500;
        color: var(--dim);
        margin: 0;
        padding: 12px var(--gap);
        border-bottom: 1px solid var(--rule);
    }

    .empty { padding: 10px var(--gap); margin: 0; }
</style>