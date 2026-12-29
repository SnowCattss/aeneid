<script>
    import { job, reply, stop, running } from "./job.svelte.js"

    // Log scrolls to its newest line whenever one is added
    let log= $state()

    $effect(() => {
        job.messages.length
        if (log) log.scrollTop= log.scrollHeight
    })
</script>

<aside class="side">
    <h2>
        Messages
        {#if running()}
            <span class="lamp"></span><span class="state">{job.kind} {job.state}</span>
            <button onclick={stop}>Stop</button>
        {:else if job.state}
            <span class="state {job.state}">{job.kind} {job.state}</span>
        {/if}
    </h2>

    <div class="log" bind:this={log}>
        {#each job.messages as line}
            <div class={line.kind}><span class="time">{line.time}</span>{line.text}</div>
        {/each}
    </div>

    {#if job.question}
        <div class="ask">
            <p>{job.question}</p>
            <div class="row">
                <button class="go" onclick={() => reply(true)}>Yes</button>
                <button onclick={() => reply(false)}>No</button>
            </div>
        </div>
        <div class="below"></div>
    {/if}

    {#if job.error && !running()}
        <p class="problem">{job.error}</p>
    {/if}
</aside>

<style>
    .side {
        border-left: 1px solid var(--rule);
        background: var(--panel);
        display: flex;
        flex-direction: column;
        height: calc(100vh - 49px);
        position: sticky;
        top: 0;
    }

    h2 {
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: var(--size-small);
        font-weight: 600;
        color: var(--dim);
        margin: 0;
        padding: 10px var(--gap);
        border-bottom: 1px solid var(--rule);
    }

    h2 button { margin-left: auto; }

    .lamp { width: 8px; height: 8px; border-radius: 50%; background: var(--signal); margin-left: 8px; }
    .state { color: var(--text); }
    .state.done { color: var(--good); margin-left: 8px; }
    .state.failed, .state.stopped { color: var(--warn); margin-left: 8px; }

    /* Log takes the room the question doesn't and scrolls */
    .log {
        flex: 1;
        overflow-y: auto;
        padding: 10px var(--gap);
        font-size: 12px;
        line-height: 1.7;
        color: var(--dim);
        white-space: pre-wrap;
    }

    .log .info { color: var(--text); }
    .log .warning { color: var(--signal); }
    .log .error { color: var(--warn); }
    .time { opacity: 0.6; margin-right: 8px; }

    /* While there's a question, the log and the empty space below share space,
       so question is half way down */
    .below { flex: 1; }

    .ask {
        margin: var(--gap);
        padding: 14px;
        border: 1px solid var(--signal);
        border-radius: var(--radius);
        background: var(--signal-soft);
    }

    .ask p { margin: 0 0 12px; }
    .row { display: flex; gap: 8px; }

    .problem { color: var(--warn); padding: 0 var(--gap) var(--gap); margin: 0; }
</style>