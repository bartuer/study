import { summarize, validateSet } from "./bench-metrics.js";

const $ = id => document.getElementById(id);
const words = "apple book chair dream earth flower garden happy island journey kind light music night ocean pencil quiet river school tree".split(" ");
const params = new URLSearchParams(location.search);
for (const id of ["task", "runtime", "model", "device", "container"]) {
  if (params.has(id)) $(id).value = params.get(id);
}
const previousRuns = JSON.parse(localStorage.getItem("study-bench-completed") || "{}");
let context, activeRecognition;

function status(text) { $("status").textContent = text; }

async function serviceWorker() {
  await navigator.serviceWorker.register("./bench-sw.js", { scope: "./" });
  await navigator.serviceWorker.ready;
  if (!navigator.serviceWorker.controller) {
    await new Promise(resolve => navigator.serviceWorker.addEventListener("controllerchange", resolve, { once: true }));
  }
}

function workerMessage(kind, model) {
  return new Promise((resolve, reject) => {
    const channel = new MessageChannel();
    channel.port1.onmessage = event => { channel.port1.close(); resolve(event.data); };
    channel.port1.onmessageerror = () => reject(new Error("Cache measurement message failed."));
    navigator.serviceWorker.controller.postMessage({ kind, model }, [channel.port2]);
  });
}

async function sendQueued() {
  const queued = JSON.parse(localStorage.getItem("study-bench-queue") || "[]");
  while (queued.length) {
    const response = await fetch("/report", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(queued[0])
    });
    if (!response.ok) throw new Error("Report HTTP " + response.status);
    queued.shift();
    localStorage.setItem("study-bench-queue", JSON.stringify(queued));
  }
}

async function publish(report) {
  $("results").textContent = JSON.stringify(report, null, 2);
  const queued = JSON.parse(localStorage.getItem("study-bench-queue") || "[]");
  queued.push(report);
  localStorage.setItem("study-bench-queue", JSON.stringify(queued));
  try { await sendQueued(); status("Report saved. Repeat offline after reopening this URL."); }
  catch { status("Report queued on this device. Restore connectivity, then send queued reports."); }
}

function nextGesture(word) {
  status("Tap Speak next word, then say: " + word);
  $("next").disabled = false;
  return new Promise(resolve => {
    $("next").onclick = () => { $("next").disabled = true; resolve(); };
  });
}

function recognize() {
  return new Promise((resolve, reject) => {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) { reject(new Error("SpeechRecognition unavailable")); return; }
    const recognition = new Recognition();
    activeRecognition = recognition;
    recognition.lang = "en-US";
    recognition.interimResults = true;
    let ended, finalAt, transcript;
    recognition.onspeechend = () => { ended = performance.now(); };
    recognition.onresult = event => {
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) {
          finalAt = performance.now();
          transcript = event.results[i][0].transcript;
        }
      }
    };
    recognition.onerror = event => reject(new Error("Recognition: " + event.error));
    recognition.onend = () => {
      activeRecognition = null;
      $("stop").disabled = true;
      if (transcript === undefined || ended === undefined || finalAt < ended) {
        reject(new Error("No final result after an observed speechend; latency unmeasured."));
      } else resolve({ text: transcript, latency: finalAt - ended });
    };
    $("stop").disabled = false;
    recognition.start();
  });
}

function speak(text) {
  return new Promise((resolve, reject) => {
    if (!window.speechSynthesis) { reject(new Error("speechSynthesis unavailable")); return; }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-US";
    const start = performance.now();
    let latency;
    utterance.onstart = () => { latency = performance.now() - start; };
    utterance.onerror = event => reject(new Error("Synthesis: " + event.error));
    utterance.onend = () => latency === undefined ? reject(new Error("No synthesis start event")) : resolve(latency);
    speechSynthesis.speak(utterance);
  });
}

async function loadRuntime(runtime, model, device) {
  if (runtime === "native") return null;
  if (runtime === "candle") throw new Error("Candle Whisper has no verified adapter in this harness; not measured.");
  if (runtime === "kokoro") {
    const { KokoroTTS } = await import("https://cdn.jsdelivr.net/npm/kokoro-js@1.2.1/dist/kokoro.web.js");
    return KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX", { device, dtype: "q8" });
  }
  const { pipeline, env } = await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1/dist/transformers.web.js");
  env.allowLocalModels = false;
  env.useBrowserCache = false;
  env.backends.onnx.wasm.numThreads = Math.max(1, navigator.hardwareConcurrency || 1);
  return pipeline("automatic-speech-recognition", model, { device, dtype: "q8" });
}

async function decode(file) {
  const audio = await context.decodeAudioData(await file.arrayBuffer());
  const offline = new OfflineAudioContext(1, Math.ceil(audio.duration * 16000), 16000);
  const source = offline.createBufferSource();
  source.buffer = audio;
  source.connect(offline.destination);
  source.start();
  return (await offline.startRendering()).getChannelData(0);
}

async function playGenerated(audio) {
  const buffer = context.createBuffer(1, audio.audio.length, audio.sampling_rate);
  buffer.copyToChannel(audio.audio, 0);
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.connect(context.destination);
  const finished = new Promise(resolve => { source.onended = resolve; });
  source.start();
  return { scheduledAt: performance.now(), finished };
}

async function run() {
  if (!$("container").value) { status("Choose the actual browser container first."); return; }
  $("run").disabled = true;
  const task = $("task").value, runtime = $("runtime").value, device = $("device").value;
  const model = runtime === "native" ? "browser-en-US" :
    runtime === "kokoro" ? "onnx-community/Kokoro-82M-v1.0-ONNX" : $("model").value;
  const key = [task, runtime, model, device, $("setid").value].join(":");
  const report = {
    kind: "runtime", timestamp: new Date().toISOString(), container: $("container").value,
    userAgent: navigator.userAgent, platform: navigator.platform, maxTouchPoints: navigator.maxTouchPoints,
    task, runtime, model, device: runtime === "native" ? "browser" : device, dtype: runtime === "native" ? null : "q8",
    test_set: $("setid").value, offline: !navigator.onLine, second_open: Boolean(previousRuns[key]),
    input_mode: task === "tts" ? "text" : runtime === "native" ? "live" : "local-audio",
    latency_basis: task === "asr" ? runtime === "native" ? "speechend-to-final" : "complete-audio-to-final" :
      runtime === "native" ? "speak-to-onstart" : "generate-to-audio-scheduled",
    voice_accepted: task === "tts" ? $("accepted").checked : null,
    status: "running", metrics: null
  };
  const samples = [];
  let started, loadMs, firstResult;
  try {
    if (!["public-smoke"].includes(report.test_set) && !/^[a-zA-Z0-9_.-]{1,64}$/.test(report.test_set)) {
      throw new Error("Use a non-personal alphanumeric test-set ID.");
    }
    if (runtime === "transformers" && task !== "asr" || runtime === "kokoro" && task !== "tts") {
      throw new Error("Runtime/task mismatch: Transformers ASR or Kokoro TTS.");
    }
    context = new AudioContext();
    await context.resume();
    await serviceWorker();
    await workerMessage("reset", model);
    const referenceFile = $("references").files[0];
    report.reference_set_loaded = Boolean(referenceFile);
    const set = referenceFile ? validateSet(JSON.parse(await referenceFile.text())) :
      words.map(text => ({ text: task === "tts" ? `Please say the word ${text}.` : text }));
    if (!referenceFile && report.test_set !== "public-smoke") throw new Error("Load the declared test-set JSON.");
    const files = new Map(Array.from($("audio").files, file => [file.name, file]));
    if (task === "asr" && runtime !== "native" && runtime !== "candle" &&
        set.some(item => !files.has(item.file))) throw new Error("Select every audio file named in the reference JSON.");
    status("Loading " + model + "...");
    started = performance.now();
    const engine = await loadRuntime(runtime, model, device);
    loadMs = performance.now() - started;
    for (const item of set) {
      let actual = "", latency;
      if (task === "asr" && runtime === "native") {
        await nextGesture(item.text);
        const result = await recognize();
        actual = result.text; latency = result.latency;
      } else if (task === "asr") {
        status(`ASR ${samples.length + 1}/20`);
        const input = await decode(files.get(item.file));
        const start = performance.now();
        const result = await engine(input);
        latency = performance.now() - start; actual = result.text;
      } else if (runtime === "native") {
        status(`TTS ${samples.length + 1}/20`);
        latency = await speak(item.text);
      } else {
        status(`TTS ${samples.length + 1}/20`);
        const start = performance.now();
        const audio = await engine.generate(item.text, { voice: "af_heart" });
        const playback = await playGenerated(audio);
        latency = playback.scheduledAt - start;
        await playback.finished;
      }
      if (firstResult === undefined) {
        // Exclude human wait/audio duration: first-result is load plus first task latency.
        firstResult = loadMs + latency;
      }
      samples.push({ expected: item.text, actual, latency });
    }
    report.status = "complete";
    report.voice_accepted = task === "tts" ? $("accepted").checked : null;
    const completed = JSON.parse(localStorage.getItem("study-bench-completed") || "{}");
    completed[key] = true;
    localStorage.setItem("study-bench-completed", JSON.stringify(completed));
  } catch (error) {
    report.status = "error";
    // Never upload library error messages that may contain local file names or transcripts.
    report.error = "Run failed; inspect the on-device status.";
    status(error.message);
    $("results").textContent = error.message;
  } finally {
    report.metrics = { ...summarize(samples, task), load_ms: loadMs ?? null, first_result_ms: firstResult ?? null };
    if (navigator.serviceWorker.controller) {
      try { Object.assign(report.metrics, await workerMessage("stats")); }
      catch { report.metrics.byte_measurement = "unavailable"; }
    }
    report.offline_second_open = report.status === "complete" && report.offline && report.second_open;
    await context?.close();
    const failure = report.status === "error" ? $("status").textContent : null;
    await publish(report);
    if (failure) status(failure + "\nAggregate failure report saved or queued.");
    $("run").disabled = false;
  }
}

$("run").addEventListener("click", run);
$("stop").addEventListener("click", () => activeRecognition?.stop());
$("send").addEventListener("click", async () => {
  try { await sendQueued(); status("Queued reports sent."); }
  catch (error) { status(error.message); }
});
