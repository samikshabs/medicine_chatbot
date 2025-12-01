import React, { useState, useEffect } from "react";
import { BrowserRouter as Router, Routes, Route, Navigate } from "react-router-dom";
import UserForm from "./components/UserForm";
import ChatBot from "./components/ChatBot";
import Signin from "./components/Signin";
import Signup from "./components/Signup";
import OcrScanner from "./components/OcrScanner";
import Home from "./components/Home";

function App() {
  const [isSignedIn, setIsSignedIn] = useState(false);

  useEffect(() => {
    if (localStorage.getItem("user_id")) {
      setIsSignedIn(true);
    }
  }, []);

  const ProtectedRoute = ({ element }) => {
    return isSignedIn ? element : <Navigate to="/signin" />;
  };

  return (
    <Router>
      <Routes>
        {/* Home is now a protected page */}
        <Route path="/" element={<ProtectedRoute element={<Home />} />} />

        {/* Auth routes */}
        <Route path="/signin" element={<Signin setIsSignedIn={setIsSignedIn} />} />
        <Route path="/signup" element={<Signup setIsSignedIn={setIsSignedIn} />} />

        {/* Protected feature pages */}
        <Route path="/userform" element={<ProtectedRoute element={<UserForm />} />} />
        <Route path="/chatbot" element={<ProtectedRoute element={<ChatBot />} />} />
        <Route path="/ocr" element={<ProtectedRoute element={<OcrScanner />} />} />

        {/* Fallback */}
        <Route path="*" element={<Navigate to="/" />} />
      </Routes>
    </Router>
  );
}

export default App;
