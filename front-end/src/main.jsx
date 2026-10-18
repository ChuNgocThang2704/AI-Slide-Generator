import React from 'react'
import ReactDOM from 'react-dom/client'
import './index.css'
import './theme.css'
import App from './App.jsx'
import { I18nProvider } from './i18n/I18nProvider.jsx'
import { ThemeProvider } from './theme/ThemeContext.jsx'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <I18nProvider>
      <ThemeProvider>
        <App />
      </ThemeProvider>
    </I18nProvider>
  </React.StrictMode>,
)
