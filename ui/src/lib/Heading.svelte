<script>
    // Page heading. $props: what the page that uses it passes in
    let { name, latin, meaning }= $props()
</script>

<header>
    <h1>{name}</h1>
    <p class="epigraph"><i>{latin}</i></p>
</header>

<style>
    header { margin-bottom: 24px; }

    h1 { font-size: 20px; font-weight: 600; margin: 0 0 2px; }

    .epigraph { color: var(--dim); font-size: var(--size-small); margin: 0; }
</style>