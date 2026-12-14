(async () => {
    const list = document.querySelector("section");
    const toggle = document.querySelector("#toggle");
    toggle.onclick = () => {
        list.hidden = !list.hidden;
        toggle.textContent = list.hidden ? "Show cards" : "Collapse cards";
    };
    const workers = await (await fetch("workers")).json();
    const panels = [];
    function select(active) {
        for (const panel of panels) {
            panel.frame.hidden = panel !== active;
            panel.card.classList.toggle("selected", panel === active);
        }
        document.title = active.frame.title + " · Llama GUI";
    }
    for (const worker of workers) {
        const card = document.querySelector("template").content.firstElementChild.cloneNode(true);
        const frame = document.createElement("iframe");
        const origin = new URL(worker.url).origin;
        const panel = {card, frame, origin};
        panels.push(panel);
        frame.title = worker.name;
        frame.src = worker.url;
        card.classList.toggle("arc",worker.backend==="Vulkan");
        card.querySelector("strong").textContent = worker.name.replace("NVIDIA GeForce ","");
        card.querySelector("small").textContent = worker.backend+" · API "+worker.api;
        card.onclick = event => {
            select(panel);
            const b = event.target.closest("button");
            if (!b) return;
            const action = b.dataset.action || (b.classList.contains("run") ? "start" : "stop");
            if (action==="stop" && !confirm("Stop the process on "+worker.name+"?")) return;
            if (action==="start" || action==="stop") b.disabled=true;
            frame.contentWindow.postMessage(action,origin);
        };
        list.append(card);
        document.querySelector("main").append(frame);
    }
    select(panels[0]);
    function status(panel, data) {
        const card = panel.card;
        card.querySelector("em").textContent = data.state;
        card.querySelector("p").textContent = data.model || (data.state==="Offline" ? "Worker unavailable" : "Choose a model below");
        card.querySelectorAll("span")[1].textContent = (data.speed ?? "—")+" tok/s";
        card.querySelector(".run").disabled = data.busy || !!data.running;
        card.querySelector(".stop").disabled = data.busy || !data.running;
    }
    window.addEventListener("message",event => {
        const panel = panels.find(p => p.origin===event.origin && p.frame.contentWindow===event.source);
        if (!panel || typeof event.data?.state!=="string") return;
        status(panel,event.data);
        clearTimeout(panel.timer);
        panel.timer=setTimeout(()=>status(panel,{state:"Offline",busy:true}),20000);
    });
    async function memory() {
        try {
            const readings = await (await fetch("memory")).json();
            panels.forEach(({card},i) => {
                const [used,total] = readings[i] || [];
                card.querySelector("span").textContent = total ? "VRAM  "+(used/1024).toFixed(1)+" / "+(total/1024).toFixed(1)+" GiB" : "VRAM unavailable";
                card.querySelector("progress").value = total ? used*100/total : 0;
            });
        } catch (err) {console.warn("Dashboard disconnected",err);toggle.textContent="Dashboard offline";}
        setTimeout(memory,4000);
    }
    memory();
})().catch(err=>{document.querySelector("main").textContent="Dashboard unavailable. Check the launcher console.";console.error(err);});
