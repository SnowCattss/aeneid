// @ts-nocheck
// Job pages are showing: started here, then asked every second until finished.
// A .svelte.js file can hold $state, every page and the messages panel share one job.
import { found } from "./search.svelte.js"

// ---------- Constants ----------

const FINISHED= ["done", "failed", "stopped"]
const EVERY= 1000          // milliseconds

// ---------- The job ----------

export const job= $state({
    id: null,
    kind: "",
    state: "",
    question: null,
    error: "",
    result: null,
    messages: [],
})

// ---------- Main Functions ----------

// Start a job: address /api/search or /api/build, asked is what to send
export async function start(address, asked) {
    const answer= await fetch(address, { method: "POST", headers: { "Content-Type": "application/json" },
                                         body: JSON.stringify(asked) })
    const view= await answer.json()

    if (!answer.ok) {
        job.error= view.error
        return
    }

    job.messages= []
    take(view)
    setTimeout(poll, EVERY)
}

//Buttons under a question
export async function reply(yes) {
    await send(`/api/jobs/${job.id}/answer`, { yes })
}

export async function stop() {
    await send(`/api/jobs/${job.id}/stop`, {})
}

export function running() {
    return job.id!== null && !FINISHED.includes(job.state)
}

// ---------- Helper Functions ----------

//Ask for the messages (from the ones already in), until job finishes
async function poll() {
    const answer= await fetch(`/api/jobs/${job.id}?since=${job.messages.length}`)
    take(await answer.json())

    if (!FINISHED.includes(job.state)) {
        setTimeout(poll, EVERY)
    }
}

// Copy what server said into shared job; messages added not replaced
function take(view) {
    job.id= view.id
    job.kind= view.kind
    job.state= view.state
    job.question= view.question
    job.error= view.error
    job.result= view.result
    job.messages.push(...view.messages)
        // A finished search's results stay on Sibyl
    if (view.kind== "search" && view.state== "done") {
        found.summary= view.result
    }
}

async function send(address, asked) {
    await fetch(address, { method: "POST", headers: { "Content-Type": "application/json" },
                           body: JSON.stringify(asked) })
}