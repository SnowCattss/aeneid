<script>
    let { title, children }= $props()
</script>

<section>
    <h2>{title}</h2>
    <p class="note">{@render children()}</p>
</section>

<style>
    section {
        border: 1px dashed var(--rule);
        border-radius: var(--radius);
        padding: 14px var(--gap);
        margin-bottom: var(--gap);
    }

    h2 {
        font-family: var(--font-data);
        font-size: var(--size-small);
        font-weight: 500;
        color: var(--dim);
        margin: 0 0 6px;
    }

    p { margin: 0; }
</style>