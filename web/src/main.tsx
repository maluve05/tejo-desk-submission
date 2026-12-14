import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { SessionProvider } from "./auth/SessionContext";
import { ToastProvider } from "./components/ToastContext";
import { ConsentProvider } from "./consent/ConsentContext";
import { LanguageProvider } from "./i18n/LanguageContext";
import { ThemeProvider } from "./theme/ThemeContext";
import "./styles/tokens.css";
import "./styles/app.css";
import "./styles/chat-voice.css";
import "./styles/glass.css";
import "./styles/motion.css";

const root = document.getElementById("root");
if (root) {
  createRoot(root).render(
    <StrictMode>
      <ThemeProvider>
        <LanguageProvider>
          <ConsentProvider>
            <ToastProvider>
              <SessionProvider>
                <App />
              </SessionProvider>
            </ToastProvider>
          </ConsentProvider>
        </LanguageProvider>
      </ThemeProvider>
    </StrictMode>,
  );
}
