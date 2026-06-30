"use client";

import React, { useState } from "react";

// Mock Project Database
const INITIAL_PROJECTS = [
  {
    id: "proj_01",
    title: "Quantum Superposition Explained",
    script: "Imagine being in two places at once. That is the core of quantum superposition...",
    duration: 30,
    aspectRatio: "9:16",
    style: "cinematic",
    status: "RENDERED",
    createdAt: "2026-06-30 14:00",
  },
  {
    id: "proj_02",
    title: "The Birth of Supernovae",
    script: "When a massive star runs out of fuel, it collapses under its own gravity...",
    duration: 60,
    aspectRatio: "16:9",
    style: "anime",
    status: "DRAFT",
    createdAt: "2026-06-30 18:22",
  }
];

export default function Dashboard() {
  const [projects, setProjects] = useState(INITIAL_PROJECTS);
  const [title, setTitle] = useState("");
  const [script, setScript] = useState("");
  const [duration, setDuration] = useState(30);
  const [aspectRatio, setAspectRatio] = useState("9:16");
  const [style, setStyle] = useState("cinematic");

  const [activeJob, setActiveJob] = useState<any>(null);
  const [generationStep, setGenerationStep] = useState(0);

  // Trigger Mock Generation Pipeline to demonstrate workers
  const handleGenerate = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title || !script) return;

    const newJob = {
      id: "job_" + Math.random().toString(36).substr(2, 9),
      title: title,
      status: "RUNNING",
      stepName: "Researching topic details...",
      progress: 10,
    };
    setActiveJob(newJob);
    setGenerationStep(1);

    // Simulate multi-stage pipeline (representing Celery tasks)
    setTimeout(() => {
      setActiveJob((prev: any) => ({ ...prev, stepName: "Orchestrating timeline plan...", progress: 30 }));
      setGenerationStep(2);
    }, 2000);

    setTimeout(() => {
      setActiveJob((prev: any) => ({ ...prev, stepName: "Synthesizing voice narration...", progress: 50 }));
      setGenerationStep(3);
    }, 4000);

    setTimeout(() => {
      setActiveJob((prev: any) => ({ ...prev, stepName: "Rendering video scenes via Wan API...", progress: 75 }));
      setGenerationStep(4);
    }, 6000);

    setTimeout(() => {
      setActiveJob((prev: any) => ({ ...prev, stepName: "Mixing backing track & subtitle burn...", progress: 95 }));
      setGenerationStep(5);
    }, 8000);

    setTimeout(() => {
      setActiveJob(null);
      setGenerationStep(0);
      
      const newProj = {
        id: "proj_" + Math.random().toString(36).substr(2, 9),
        title: title,
        script: script,
        duration: duration,
        aspectRatio: aspectRatio,
        style: style,
        status: "RENDERED",
        createdAt: "2026-06-30 Just Now",
      };
      setProjects([newProj, ...projects]);
      setTitle("");
      setScript("");
    }, 10000);
  };

  return (
    <div className="min-h-screen bg-[#07080b] text-slate-100 flex flex-col">
      {/* Premium Navigation Header */}
      <header className="border-b border-slate-800 bg-[#0d0e12]/80 backdrop-blur-md sticky top-0 z-50 px-6 py-4 flex justify-between items-center">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-indigo-500 to-violet-600 flex items-center justify-center font-bold text-white shadow-lg shadow-indigo-500/20">
            AV
          </div>
          <div>
            <h1 className="font-bold text-xl tracking-tight bg-clip-text text-transparent bg-gradient-to-r from-white to-slate-400">
              AuraVideo AI
            </h1>
            <p className="text-[10px] text-indigo-400 font-semibold uppercase tracking-wider">
              AI Video Synthesis Engine v1.0
            </p>
          </div>
        </div>
        <div className="flex items-center gap-4">
          <span className="px-3 py-1 text-xs rounded-full bg-emerald-950/80 border border-emerald-800 text-emerald-400 flex items-center gap-1.5 font-medium">
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            Broker Connection Active
          </span>
          <div className="text-xs text-slate-400 bg-slate-900 border border-slate-800 rounded-lg px-3 py-1.5 font-medium">
            Project Workspace: <span className="text-indigo-400 font-bold">Default</span>
          </div>
        </div>
      </header>

      {/* Main Layout Grid */}
      <main className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-8 p-6 max-w-7xl mx-auto w-full">
        {/* Left Side: Generation Control Panel */}
        <section className="lg:col-span-5 flex flex-col gap-6">
          <div className="border border-slate-800/80 bg-[#0d0e12]/60 rounded-2xl p-6 shadow-xl relative overflow-hidden">
            {/* Ambient background glow */}
            <div className="absolute top-0 right-0 -mr-16 -mt-16 w-32 h-32 bg-indigo-500/10 rounded-full blur-2xl pointer-events-none"></div>
            
            <h2 className="text-lg font-bold text-white mb-1">Create New Video</h2>
            <p className="text-xs text-slate-400 mb-6">Define your concept. The system automatically processes research, scenes, assets, and subtitle composite rendering.</p>

            <form onSubmit={handleGenerate} className="flex flex-col gap-4">
              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">Video Title</label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g., Quantum Physics Explained"
                  className="w-full bg-[#13151c] border border-slate-800 focus:border-indigo-500 rounded-xl px-4 py-3 text-sm focus:outline-none transition-all placeholder:text-slate-600"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">Narrator Script</label>
                <textarea
                  value={script}
                  onChange={(e) => setScript(e.target.value)}
                  placeholder="Type the exact narration script you want the voice synthesizers to read..."
                  rows={6}
                  className="w-full bg-[#13151c] border border-slate-800 focus:border-indigo-500 rounded-xl px-4 py-3 text-sm focus:outline-none transition-all placeholder:text-slate-600 resize-none"
                  required
                />
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">Duration (Seconds)</label>
                  <input
                    type="number"
                    value={duration}
                    onChange={(e) => setDuration(Number(e.target.value))}
                    min={5}
                    max={180}
                    className="w-full bg-[#13151c] border border-slate-800 focus:border-indigo-500 rounded-xl px-4 py-3 text-sm focus:outline-none transition-all"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">Aspect Ratio</label>
                  <select
                    value={aspectRatio}
                    onChange={(e) => setAspectRatio(e.target.value)}
                    className="w-full bg-[#13151c] border border-slate-800 focus:border-indigo-500 rounded-xl px-4 py-3 text-sm focus:outline-none transition-all"
                  >
                    <option value="9:16">9:16 (Shorts/TikTok)</option>
                    <option value="16:9">16:9 (Landscape)</option>
                    <option value="1:1">1:1 (Square)</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 uppercase tracking-wider mb-2">Artistic Style</label>
                <select
                  value={style}
                  onChange={(e) => setStyle(e.target.value)}
                  className="w-full bg-[#13151c] border border-slate-800 focus:border-indigo-500 rounded-xl px-4 py-3 text-sm focus:outline-none transition-all"
                >
                  <option value="cinematic">Cinematic Portrait</option>
                  <option value="anime">Sci-Fi Anime Art Style</option>
                  <option value="hyperreal">Hyper-Realistic Photo</option>
                  <option value="3d-render">Pixar 3D Render style</option>
                </select>
              </div>

              <button
                type="submit"
                disabled={activeJob !== null}
                className="w-full py-4 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-600 hover:from-indigo-600 hover:to-violet-700 disabled:from-slate-800 disabled:to-slate-800 disabled:cursor-not-allowed text-white text-sm font-bold shadow-lg shadow-indigo-500/10 hover:shadow-indigo-500/20 active:scale-[0.98] transition-all mt-4"
              >
                {activeJob ? "Pipeline Execution In Progress..." : "Dispatch Video Generation"}
              </button>
            </form>
          </div>
        </section>

        {/* Right Side: Execution Jobs & Project Registry */}
        <section className="lg:col-span-7 flex flex-col gap-6">
          {/* Active Job Progression Display */}
          {activeJob && (
            <div className="border border-indigo-500/30 bg-indigo-950/10 rounded-2xl p-6 shadow-xl relative overflow-hidden animate-pulse">
              <div className="absolute top-0 right-0 bg-indigo-500/15 text-indigo-300 text-[10px] uppercase font-bold tracking-wider px-3 py-1.5 rounded-bl-xl border-l border-b border-indigo-500/20">
                Active Job Tracking
              </div>
              <h3 className="text-sm font-bold text-white mb-1">Processing: {activeJob.title}</h3>
              <p className="text-xs text-indigo-400 mb-4 font-mono">{activeJob.stepName}</p>

              {/* Progress Bar */}
              <div className="w-full h-2 bg-slate-900 rounded-full overflow-hidden mb-6">
                <div 
                  className="h-full bg-gradient-to-r from-indigo-400 to-violet-500 transition-all duration-500" 
                  style={{ width: `${activeJob.progress}%` }}
                ></div>
              </div>

              {/* Multi-Stage Visual Pipeline Checklist */}
              <div className="grid grid-cols-5 gap-2 text-center">
                {[
                  { label: "Research", step: 1 },
                  { label: "Planning", step: 2 },
                  { label: "Voice Synthesize", step: 3 },
                  { label: "Video Render", step: 4 },
                  { label: "Mixing / Output", step: 5 }
                ].map((item) => (
                  <div key={item.step} className="flex flex-col items-center">
                    <div className={`w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold mb-1.5 transition-all ${
                      generationStep >= item.step 
                        ? "bg-indigo-500 text-white shadow-md shadow-indigo-500/30" 
                        : "bg-slate-800 text-slate-500 border border-slate-700"
                    }`}>
                      {item.step}
                    </div>
                    <span className={`text-[9px] font-medium transition-all ${
                      generationStep >= item.step ? "text-indigo-300" : "text-slate-500"
                    }`}>{item.label}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Project Catalog List */}
          <div className="border border-slate-800/80 bg-[#0d0e12]/60 rounded-2xl p-6 shadow-xl flex-1 flex flex-col">
            <h2 className="text-lg font-bold text-white mb-1">Your Video Projects</h2>
            <p className="text-xs text-slate-400 mb-6">Review, download, or edit completed videos and in-progress workspaces.</p>

            <div className="flex-1 flex flex-col gap-4 overflow-y-auto max-h-[450px]">
              {projects.map((proj) => (
                <div key={proj.id} className="border border-slate-800/60 bg-[#12141c]/50 hover:bg-[#12141c]/80 rounded-xl p-4 flex justify-between items-center transition-all">
                  <div className="flex flex-col gap-1.5 max-w-[70%]">
                    <h4 className="text-sm font-bold text-white tracking-wide truncate">{proj.title}</h4>
                    <p className="text-xs text-slate-400 line-clamp-1">{proj.script}</p>
                    <div className="flex items-center gap-3 text-[10px] text-slate-500 font-medium">
                      <span>{proj.createdAt}</span>
                      <span>•</span>
                      <span>{proj.duration}s</span>
                      <span>•</span>
                      <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400 font-bold uppercase">{proj.aspectRatio}</span>
                      <span>•</span>
                      <span className="px-1.5 py-0.5 rounded bg-indigo-950/40 border border-indigo-900/30 text-indigo-400 capitalize">{proj.style}</span>
                    </div>
                  </div>
                  <div>
                    {proj.status === "RENDERED" ? (
                      <button className="px-4 py-2 text-xs rounded-lg bg-indigo-500/10 border border-indigo-500/20 text-indigo-300 hover:bg-indigo-500 hover:text-white font-bold transition-all">
                        Download MP4
                      </button>
                    ) : (
                      <span className="px-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-800 text-slate-500 font-bold uppercase">
                        Draft
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      </main>

      {/* Footer Branding */}
      <footer className="border-t border-slate-900 bg-[#07080b] py-6 px-6 text-center text-xs text-slate-600">
        &copy; 2026 AuraVideo AI Platform. Designed under strict SOLID & Clean Monorepo Architecture guidelines.
      </footer>
    </div>
  );
}
