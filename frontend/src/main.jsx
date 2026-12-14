import { createRoot } from "react-dom/client";
import App from "./app/App.jsx";
import { startMotion } from "./app/motion";
import "./styles/index.css";

startMotion();

createRoot(document.getElementById("root")).render(<App />);
