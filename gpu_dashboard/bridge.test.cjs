const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
test("only the dashboard can start, stop and navigate its worker", async () => {
    let handler, running=true, section, updates=[];
    const origin="http://127.0.0.1:5300";
    const parent={postMessage(data,target){assert.equal(target,origin);updates.push(data);}};
    const status={active_runtime:{tool:"llama-server",model:"models/model.gguf"},ready:true};
    const ctx={
        parent, AbortSignal, console, setTimeout(){},
        window:{addEventListener(name,cb){handler=cb;}},
        document:{querySelector(selector){return {click(){section=selector;}};}},
        async fetch(){return {ok:true,json:async()=>({...status,running}),
            text:async()=>"llamacpp:tokens_predicted_total 60\nllamacpp:tokens_predicted_seconds_total 3\n"};},
        async launchLlama(){running=true;},async stopLlama(){running=false;}
    };
    vm.runInNewContext(fs.readFileSync(__dirname+"/bridge.js","utf8").replace("__DASHBOARD__",origin),ctx);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(updates[0].speed,"20.0");
    assert.equal(updates[0].model,"model.gguf");
    const send=(data,source=parent,url=origin)=>handler({origin:url,source,data});
    await send("stop",parent,"http://example.org");
    await send("stop",{});
    assert.equal(running,true);
    await send("stop");
    assert.equal(running,false);
    await send("start");
    assert.equal(running,true);
    await send("chat");
    assert.match(section,/chat/);
});
