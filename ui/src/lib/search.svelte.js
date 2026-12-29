// @ts-nocheck
// Sibyl's form and its last result. Kept here to be able to sswitch pages

// ---------- The form and the last search ----------

export const form= $state({
    loaded: false,
    categories: [],
    values: {},             //whats typed in each box
    single_cell: false,
    refresh: false,
    offline: false,
})

export const found= $state({ summary: null })

// ---------- Main Functions ----------

//Fill from settings.yaml, the first time Sibyl is opened
export async function load_form() {
    if (form.loaded) return

    const answer= await fetch("/api/search/form")
    const start= await answer.json()

    form.categories= start.categories
    form.values= Object.fromEntries(start.categories.map(category => [category, start.values[category].join(", ")]))
    form.single_cell= start.single_cell
    form.loaded= true
}

//What to search for: each box split at commas. An empty box isn't searched
export function plan() {
    const asked= {}

    for (const category of form.categories) {
        const values= form.values[category].split(",").map(value => value.trim()).filter(value => value)

        if (values.length) {
            asked[category]= values
        }
    }

    return asked
}

// "cell_line" -> "Cell line"
export function title_of(category) {
    const words= category.replaceAll("_", " ")
    return words[0].toUpperCase() + words.slice(1)
}