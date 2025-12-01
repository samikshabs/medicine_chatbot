// src/components/OcrScanner.jsx
import React, { useState, useRef, useEffect } from "react";
import Navbar from "./Navbar";

const BACKEND = "http://127.0.0.1:8000/ocr/";

const OcrScanner = () => {
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [isProcessing, setIsProcessing] = useState(false);

  const [status, setStatus] = useState({ text: "Ready", type: "ready" });

  const [result, setResult] = useState({
    drugName: "—",
    salt: "—",
    descriptionPoints: [],
    sideEffects: [],
    noMatch: false,
  });

  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const [isCameraOn, setIsCameraOn] = useState(false);

  // cleanup stream + object URLs
  useEffect(() => {
    return () => {
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
      }
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const resetResult = () => {
    setResult({
      drugName: "—",
      salt: "—",
      descriptionPoints: [],
      sideEffects: [],
      noMatch: false,
    });
    setStatus({ text: "Ready", type: "ready" });
  };

  const handleFileChange = (e) => {
    const f = e.target.files && e.target.files[0];
    setFile(f || null);
    resetResult();

    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
    }

    if (f) {
      const url = URL.createObjectURL(f);
      setPreviewUrl(url);
    } else {
      setPreviewUrl(null);
    }
  };

  const parseBackendResult = (data) => {
    if (data.error) {
      return {
        status: { text: "Server Error", type: "danger" },
        result: {
          drugName: "—",
          salt: "—",
          descriptionPoints: [],
          sideEffects: [],
          noMatch: false,
        },
      };
    }

    if (data.matched_drug === "No match found") {
      return {
        status: { text: "No Match", type: "danger" },
        result: {
          drugName: "No match found",
          salt: "—",
          descriptionPoints: [],
          sideEffects: [],
          noMatch: true,
        },
      };
    }

    const drug = data.matched_drug || data;
    const name = drug.product_name || drug.name || "—";
    const salt = drug.salt_composition || "—";

    const description = drug.description || "";
    const descriptionPoints = description
      .split(/\.|\n/)
      .map((s) => s.trim())
      .filter(Boolean)
      .map((s) => (s.endsWith(".") ? s : s + "."));

    const se = drug.side_effects || "";
    const sideEffects = se
      .split(/[;,]/)
      .map((s) => s.trim())
      .filter(Boolean);

    return {
      status: { text: "Success", type: "success" },
      result: {
        drugName: name,
        salt,
        descriptionPoints,
        sideEffects,
        noMatch: false,
      },
    };
  };

  const uploadImage = async (blobOrFile) => {
    if (!blobOrFile) {
      alert("Please choose an image first");
      return;
    }

    setIsProcessing(true);
    setStatus({ text: "Processing...", type: "processing" });

    try {
      const form = new FormData();
      form.append("file", blobOrFile);

      const resp = await fetch(BACKEND, { method: "POST", body: form });
      const data = await resp.json();

      const { status, result } = parseBackendResult(data);
      setStatus(status);
      setResult(result);
    } catch (err) {
      console.error(err);
      alert("Error: " + err);
      resetResult();
    } finally {
      setIsProcessing(false);
    }
  };

  const handleUploadClick = async () => {
    if (!file) {
      alert("Please choose an image first");
      return;
    }
    await uploadImage(file);
  };

  // Camera controls
  const handleStartCamera = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
        audio: false,
      });

      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      streamRef.current = stream;
      setIsCameraOn(true);
      resetResult();

      // clear selected file + preview
      setFile(null);
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
      setPreviewUrl(null);
    } catch (err) {
      console.error(err);
      alert("Cannot access camera: " + err);
    }
  };

  const handleStopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setIsCameraOn(false);
  };

  const handleCapture = () => {
    if (!isCameraOn || !videoRef.current) {
      alert("Start the camera first");
      return;
    }

    const video = videoRef.current;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth || 640;
    canvas.height = video.videoHeight || 480;

    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    canvas.toBlob(
      async (blob) => {
        if (!blob) {
          alert("Could not capture image");
          return;
        }

        const url = URL.createObjectURL(blob);
        if (previewUrl) {
          URL.revokeObjectURL(previewUrl);
        }
        setPreviewUrl(url);
        setFile(null); // use captured frame instead of <input> file

        await uploadImage(blob);
      },
      "image/jpeg",
      0.92
    );
  };

  const statusClass = (() => {
    switch (status.type) {
      case "success":
        return "ocr-status-success";
      case "danger":
        return "ocr-status-danger";
      case "processing":
        return "ocr-status-processing";
      default:
        return "ocr-status-ready";
    }
  })();

  return (
    <div className="ocr-page">
      {/* Embedded CSS so everything is in this JSX file */}
      <style>{`
        .ocr-page {
          --bg: #0f1724;
          --card: #0b1220;
          --muted: #9aa6bf;
          --accent: #4f46e5;
          --accent-2: #06b6d4;
          --glass: rgba(255,255,255,0.04);
          --success: #10b981;
          --danger: #ef4444;
          --radius: 14px;
          --glass-border: rgba(255,255,255,0.06);
          min-height: 100vh;
          padding: 32px;
          background:
            radial-gradient(1200px 600px at 10% 10%, rgba(79,70,229,0.12), transparent),
            radial-gradient(900px 500px at 90% 90%, rgba(6,182,212,0.07), transparent),
            var(--bg);
          color: #e6eef8;
          -webkit-font-smoothing: antialiased;
          font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
        }

        .ocr-wrap {
          max-width: 1100px;
          margin: 0 auto;
          display: grid;
          grid-template-columns: 520px 1fr;
          gap: 28px;
          align-items: start;
        }

        .ocr-header {
          grid-column: 1 / -1;
          display: flex;
          align-items: center;
          gap: 16px;
          margin-bottom: 6px;
        }

        .ocr-header .logo {
          width: 56px;
          height: 56px;
          border-radius: 12px;
          background: linear-gradient(135deg, var(--accent), var(--accent-2));
          display: flex;
          align-items: center;
          justify-content: center;
          font-weight: 700;
          font-size: 18px;
          box-shadow: 0 6px 18px rgba(8, 12, 20, 0.6);
        }

        .ocr-header h1 {
          margin: 0;
          font-size: 20px;
        }

        .ocr-header .lead {
          margin: 0;
          color: var(--muted);
          font-size: 14px;
        }

        .card {
          background: linear-gradient(180deg, rgba(255,255,255,0.02), rgba(255,255,255,0.01));
          border: 1px solid var(--glass-border);
          border-radius: var(--radius);
          padding: 20px;
          box-shadow: 0 8px 30px rgba(2,6,23,0.6);
          transition: transform .28s cubic-bezier(.2,.9,.3,1), box-shadow .28s;
        }

        .card:hover {
          transform: translateY(-6px);
          box-shadow: 0 18px 50px rgba(2,6,23,0.75);
        }

        .uploader {
          display: flex;
          flex-direction: column;
          gap: 12px;
          align-items: center;
          padding: 18px;
          border-radius: 12px;
          background: linear-gradient(180deg, rgba(255,255,255,0.015), transparent);
          border: 1px dashed rgba(255,255,255,0.04);
        }

        .file-input {
          display: flex;
          gap: 12px;
          align-items: center;
          width: 100%;
        }

        .file-input input[type=file] {
          display: none;
        }

        .btn {
          background: linear-gradient(90deg, var(--accent), var(--accent-2));
          padding: 10px 14px;
          border-radius: 10px;
          border: 0;
          color: white;
          font-weight: 600;
          cursor: pointer;
          box-shadow: 0 8px 20px rgba(79,70,229,0.14);
          transition: transform .18s, opacity .18s;
        }

        .btn:active {
          transform: translateY(1px);
        }

        .secondary-upload {
          background: transparent;
          border: 1px solid rgba(255,255,255,0.06);
          color: var(--muted);
        }

        .secondary {
          background: transparent;
          border: 1px solid rgba(255,255,255,0.06);
          padding: 10px 12px;
          border-radius: 10px;
          color: var(--muted);
          cursor: pointer;
        }

        .preview {
          width: 100%;
          height: 320px;
          border-radius: 10px;
          background: linear-gradient(180deg, rgba(255,255,255,0.02), rgba(255,255,255,0.01));
          display: flex;
          align-items: center;
          justify-content: center;
          overflow: hidden;
          position: relative;
          border: 1px solid rgba(255,255,255,0.03);
        }

        .controls {
          display: flex;
          gap: 10px;
          justify-content: center;
          margin-top: 12px;
        }

        .result-wrap {
          display: flex;
          flex-direction: column;
          gap: 12px;
        }

        .result-card {
          padding: 18px;
          border-radius: 12px;
          min-height: 140px;
          transition: transform .3s, opacity .3s;
          opacity: 1;
          transform: none;
          border: 1px solid rgba(255,255,255,0.04);
        }

        .title-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
        }

        .pill {
          display: inline-flex;
          gap: 8px;
          align-items: center;
          padding: 6px 10px;
          border-radius: 999px;
          background: rgba(255,255,255,0.03);
          font-weight: 600;
        }

        .list {
          margin: 10px 0 0 16px;
        }

        .muted {
          color: var(--muted);
          font-size: 13px;
        }

        .muted-label {
          font-size: 13px;
          color: var(--muted);
        }

        .ocr-drug-name {
          margin: 6px 0 0 0;
          font-size: 18px;
        }

        .ocr-status-text {
          margin-left: 8px;
        }
        .ocr-status-ready { color: var(--accent); }
        .ocr-status-processing { color: var(--accent-2); }
        .ocr-status-success { color: var(--success); }
        .ocr-status-danger { color: var(--danger); }

        .ocr-tip-row {
          display: flex;
          gap: 10px;
          align-items: center;
          justify-content: flex-end;
        }

        .overlay {
          position: fixed;
          left: 0;
          top: 0;
          right: 0;
          bottom: 0;
          display: flex;
          align-items: center;
          justify-content: center;
          background: linear-gradient(rgba(2,6,23,0.6), rgba(2,6,23,0.6));
          backdrop-filter: blur(4px);
          z-index: 9999;
          opacity: 0;
          pointer-events: none;
          transition: opacity .18s;
        }

        .overlay.show {
          opacity: 1;
          pointer-events: auto;
        }

        .spinner {
          width: 120px;
          height: 120px;
          border-radius: 18px;
          background: linear-gradient(180deg,#071123, #07122a);
          display: flex;
          align-items: center;
          justify-content: center;
          flex-direction: column;
          padding: 14px;
          border: 1px solid rgba(255,255,255,0.04);
        }

        .spinner-title {
          font-weight: 700;
          color: var(--accent);
        }

        .spinner-subtitle {
          font-size: 12px;
          color: var(--muted);
          margin-top: 6px;
        }

        .dots {
          display: flex;
          gap: 8px;
          margin-top: 10px;
        }

        .dot {
          width: 12px;
          height: 12px;
          border-radius: 50%;
          background: var(--accent);
          animation: pop 1s infinite;
        }

        .dot:nth-child(2) { animation-delay: .12s; }
        .dot:nth-child(3) { animation-delay: .24s; }

        @keyframes pop {
          0% { transform: translateY(0); opacity: .3; }
          50% { transform: translateY(-10px); opacity: 1; }
          100% { transform: translateY(0); opacity: .3; }
        }

        @media (max-width: 880px) {
          .ocr-wrap {
            grid-template-columns: 1fr;
            padding: 20px 0;
          }
          .preview {
            height: 260px;
          }
        }
      `}</style>

      {/* floating menu */}
      <Navbar />

      <div className="ocr-wrap">
        <header className="ocr-header">
          <div className="logo">AS</div>
          <div>
            <h1>AroShield</h1>
            <p className="lead">MedScan — OCR Drug Detector</p>
          </div>
        </header>

        {/* LEFT: Upload + Camera + Preview */}
        <section className="card">
          <div className="uploader">
            <div className="file-input" style={{ width: "100%" }}>
              <label className="btn" htmlFor="fileInput">
                Choose Image
              </label>
              <input
                id="fileInput"
                type="file"
                accept="image/*"
                onChange={handleFileChange}
              />
              <button
                type="button"
                className="btn secondary-upload"
                onClick={handleUploadClick}
              >
                Send
              </button>
            </div>

            <div className="preview">
              {!previewUrl && !isCameraOn && (
                <div style={{ textAlign: "center" }} className="muted">
                  <svg
                    width="48"
                    height="48"
                    viewBox="0 0 24 24"
                    fill="none"
                    xmlns="http://www.w3.org/2000/svg"
                  >
                    <path
                      d="M4 7h4l2-3h4l2 3h4v11a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7z"
                      stroke="rgba(255,255,255,0.14)"
                      strokeWidth="1.2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                  <div style={{ marginTop: 8 }}>No image selected</div>
                  <div
                    className="muted"
                    style={{ fontSize: 12, marginTop: 8 }}
                  >
                    You can also use camera below
                  </div>
                </div>
              )}

              {isCameraOn && (
                <video
                  ref={videoRef}
                  autoPlay
                  muted
                  playsInline
                  style={{
                    display: "block",
                    maxWidth: "100%",
                    maxHeight: "100%",
                    objectFit: "contain",
                  }}
                />
              )}

              {previewUrl && !isCameraOn && (
                <img
                  src={previewUrl}
                  alt="preview"
                  style={{
                    display: "block",
                    maxWidth: "100%",
                    maxHeight: "100%",
                    objectFit: "contain",
                  }}
                />
              )}
            </div>

            <div className="controls">
              <button
                type="button"
                className="secondary"
                onClick={handleStartCamera}
                disabled={isCameraOn}
              >
                Start Camera
              </button>
              <button
                type="button"
                className="secondary"
                onClick={handleCapture}
                disabled={!isCameraOn}
              >
                Capture
              </button>
              <button
                type="button"
                className="secondary"
                onClick={handleStopCamera}
                disabled={!isCameraOn}
              >
                Stop Camera
              </button>
            </div>
          </div>
        </section>

        {/* RIGHT: Results */}
        <aside className="result-wrap">
          <div className="result-card card">
            <div className="title-row">
              <div>
                <div className="muted-label">MEDICINE DETAILS</div>
                <h2 className="ocr-drug-name">{result.drugName}</h2>
              </div>
              <div className="pill">
                Status:
                <strong className={`ocr-status-text ${statusClass}`}>
                  {status.text}
                </strong>
              </div>
            </div>

            <div style={{ marginTop: 12, fontSize: 14 }} className="muted">
              <div>
                <strong>Salt Composition:</strong>{" "}
                <span>{result.salt}</span>
              </div>

              <div style={{ marginTop: 8 }}>
                <strong>Description:</strong>
                <div className="list muted">
                  {result.descriptionPoints.length === 0 ? (
                    <span>—</span>
                  ) : (
                    <ul>
                      {result.descriptionPoints.map((p, idx) => (
                        <li key={idx}>{p}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              <div style={{ marginTop: 8 }}>
                <strong>Side Effects:</strong>
                <div className="list muted">
                  {result.sideEffects.length === 0 ? (
                    <span>—</span>
                  ) : (
                    <ul>
                      {result.sideEffects.map((s, idx) => (
                        <li key={idx}>{s}</li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div className="ocr-tip-row">
            <small className="muted">
              Tip: hold steady and ensure label is well-lit for best OCR
              results.
            </small>
          </div>
        </aside>
      </div>

      {/* Overlay */}
      <div className={`overlay ${isProcessing ? "show" : ""}`}>
        <div className="spinner">
          <div className="spinner-title">Processing...</div>
          <div className="spinner-subtitle">
            Uploading image &amp; running OCR
          </div>
          <div className="dots">
            <div className="dot"></div>
            <div className="dot"></div>
            <div className="dot"></div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default OcrScanner;
