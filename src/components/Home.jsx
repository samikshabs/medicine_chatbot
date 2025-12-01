// src/components/Home.jsx
import React from "react";
import { useNavigate } from "react-router-dom";
import Navbar from "./Navbar";

const Home = () => {
  const navigate = useNavigate();

  const goToChat = () => navigate("/chatbot");
  const goToOcr = () => navigate("/ocr");

  return (
    <div className="min-h-screen bg-slate-950 text-slate-50">
      {/* Floating menu button */}
      <Navbar />

      <div className="max-w-6xl mx-auto px-4 pt-24 pb-16">
        {/* Header brand */}
        <header className="flex items-center justify-between mb-10">
          <div>
            <h1 className="text-2xl font-extrabold tracking-tight">
              Aro<span className="text-blue-400">Shield</span>
            </h1>
            <p className="text-sm text-slate-400">
              Your smart assistant for safe medication decisions.
            </p>
          </div>
        </header>

        {/* Hero / banner */}
        <section className="rounded-2xl from-slate-900 via-slate-900/80 to-slate-800 border border-slate-700/60 p-8 mb-10 shadow-xl">
          <div className="max-w-3xl">
            <h2 className="text-3xl md:text-4xl font-extrabold mb-4">
              Your AI companion for safe and smart medication decisions.
            </h2>
            <p className="text-slate-300 mb-6">
              AroShield helps you understand your medicines, detect potential
              interactions, and get clear explanations — all in simple language.
            </p>

            <div className="flex flex-wrap gap-3">
              <button
                onClick={goToChat}
                className="inline-flex items-center justify-center px-5 py-2.5 rounded-lg bg-orange-400 text-slate-900 text-sm font-semibold shadow-md shadow-orange-400/40 hover:bg-orange-300 transition"
              >
                Chat with AI →
              </button>
              <button
                onClick={goToOcr}
                className="inline-flex items-center justify-center px-5 py-2.5 rounded-lg bg-teal-400 text-slate-900 text-sm font-semibold shadow-md shadow-teal-400/40 hover:bg-teal-300 transition"
              >
                Upload medicine image ↑
              </button>
            </div>
          </div>
        </section>

        {/* "How AroShield keeps you safe" – visual highlight */}
        <section className="bg-slate-900/60 border border-slate-700/60 rounded-2xl p-8 mb-10 shadow-lg">
          <h3 className="text-xl md:text-2xl font-semibold text-slate-50 mb-1">
            How AroShield keeps you safe
          </h3>
          <p className="text-sm text-slate-400 mb-6">
            Powered by AI • Backed by science • Designed for you
          </p>

          <div className="grid gap-6 md:grid-cols-3">
            <div className="text-center px-3">
              <div className="w-12 h-12 mx-auto rounded-full bg-blue-500/20 flex items-center justify-center mb-3">
                <span className="text-2xl">🩺</span>
              </div>
              <h4 className="font-semibold mb-1">AI-driven drug analysis</h4>
              <p className="text-sm text-slate-400">
                Detects and explains potential interactions using intelligent
                pattern recognition.
              </p>
            </div>

            <div className="text-center px-3">
              <div className="w-12 h-12 mx-auto rounded-full bg-emerald-500/20 flex items-center justify-center mb-3">
                <span className="text-2xl">💊</span>
              </div>
              <h4 className="font-semibold mb-1">Medicine insights</h4>
              <p className="text-sm text-slate-400">
                Get breakdowns of composition, usage, and cautions for your
                medications.
              </p>
            </div>

            <div className="text-center px-3">
              <div className="w-12 h-12 mx-auto rounded-full bg-indigo-500/20 flex items-center justify-center mb-3">
                <span className="text-2xl">🤖</span>
              </div>
              <h4 className="font-semibold mb-1">Conversational AI</h4>
              <p className="text-sm text-slate-400">
                Ask questions in natural language and get clear, actionable
                answers about your drugs.
              </p>
            </div>
          </div>
        </section>

        {/* Features row: Chat + OCR */}
        <section className="grid md:grid-cols-2 gap-6 mb-12">
          {/* Chat feature */}
          <div className="bg-slate-900/70 border border-slate-700/60 rounded-2xl p-6 shadow-lg text-center">
            <div className="w-12 h-12 mx-auto rounded-full bg-orange-500/20 flex items-center justify-center mb-3">
              <span className="text-2xl">⚡</span>
            </div>
            <h3 className="font-semibold text-lg mb-2">
              Ask AroShield — your AI health companion.
            </h3>
            <p className="text-sm text-slate-400 mb-4">
              Chat with AroShield to check drug safety, interactions, and
              general medication doubts in a friendly, conversational way.
            </p>
            <button
              onClick={goToChat}
              className="px-5 py-2 rounded-lg bg-orange-400 text-slate-900 font-semibold text-sm shadow-md shadow-orange-400/40 hover:bg-orange-300 transition"
            >
              Chat with AI →
            </button>
          </div>

          {/* OCR feature */}
          <div className="bg-slate-900/70 border border-slate-700/60 rounded-2xl p-6 shadow-lg text-center">
            <div className="w-12 h-12 mx-auto rounded-full bg-teal-500/20 flex items-center justify-center mb-3">
              <span className="text-2xl">📷</span>
            </div>
            <h3 className="font-semibold text-lg mb-2">
              Snap. Upload. Discover what&apos;s inside.
            </h3>
            <p className="text-sm text-slate-400 mb-4">
              Upload a photo of the pill strip or label. AroShield reads the
              text, identifies the drug, and shows key details.
            </p>
            <button
              onClick={goToOcr}
              className="px-5 py-2 rounded-lg bg-teal-400 text-slate-900 font-semibold text-sm shadow-md shadow-teal-400/40 hover:bg-teal-300 transition"
            >
              Upload image ↑
            </button>
          </div>
        </section>

        {/* About section */}
        <section className="bg-slate-900/60 border border-slate-700/60 rounded-2xl p-8 shadow-lg">
          <h2 className="text-xl md:text-2xl font-semibold mb-3">
            About AroShield
          </h2>
          <p className="text-sm text-slate-300 leading-relaxed">
            AroShield is an AI-powered platform designed to promote safe and
            informed medication use. By combining intelligent drug interaction
            analysis with real-time insights, AroShield helps users understand
            the composition, side effects, and compatibility of their medicines.
            Our mission is to simplify healthcare decision-making and empower
            individuals through intuitive technology, OCR-based label reading,
            and conversational AI support.
          </p>
        </section>
      </div>
    </div>
  );
};

export default Home;
