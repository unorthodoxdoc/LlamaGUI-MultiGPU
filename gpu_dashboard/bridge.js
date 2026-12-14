// Appended after the standard Llama GUI initialization code.
(() => {
    if (parent === window) return;
    const dashboard = "__DASHBOARD__";
    const send = data => parent.postMessage(data, dashboard);
    let busy = false;
    const get = async path => {
        const response = await fetch(path, {cache:"no-store",signal:AbortSignal.timeout(4500)});
        if (!response.ok) throw Error(String(response.status));
        return response;
    };
    async function update() {
        try {
            const s = await (await get("/api/status")).json();
            const runtime = s.active_runtime || {};
            const model = String(runtime.model || runtime.alias || runtime.preset || s.active_process_tool || "").split(/[\\/]/).pop();
            let state = s.running ? "Running" : "Idle";
            let speed = null;
            if (s.running && runtime.tool === "llama-server") {
                try {
                    const health = await (await get("/api/llama/health")).json();
                    state = health.ready ? "Ready" : health.state || "Starting";
                    if (health.ready) {
                        const metrics = await (await get("/api/llama/metrics")).text();
                        const value = key => Number(metrics.match(new RegExp("^llamacpp:"+key+"(?:\\{[^}]*\\})?\\s+(\\S+)","m"))?.[1]);
                        const seconds = value("tokens_predicted_seconds_total");
                        const count = value("tokens_predicted_total");
                        if (seconds>0 && Number.isFinite(count)) speed = (count/seconds).toFixed(1);
                    }
                } catch (err) { console.debug("Server metrics unavailable",err); }
            }
            send({state, model, running:s.running, speed, busy});
        } catch (err) {
            console.debug("Worker status unavailable",err);
            send({state:"Offline", busy:true});
        }
        setTimeout(update,2500);
    }
    window.addEventListener("message",async event => {
        if (event.origin !== dashboard || event.source !== parent) return;
        const action = event.data;
        if (["quick-launch","configure","chat"].includes(action)) {
            document.querySelector('button[data-section="'+action+'"]')?.click();
        } else if (!busy && ["start","stop"].includes(action)) {
            busy=true;
            try {
                const current = await (await get("/api/status")).json();
                if (action==="start" && !current.running) await launchLlama();
                if (action==="stop" && current.running) await stopLlama();
            } catch (err) { console.warn("Worker action failed",err); send({state:"Check worker",busy:true}); }
            finally {busy=false;}
        }
    });
    update();
})();
