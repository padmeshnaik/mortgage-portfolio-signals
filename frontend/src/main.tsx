import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import '@fontsource-variable/inter'
import './index.css'
import Dashboard from './Dashboard'
import ExperimentWorkspace from './ExperimentWorkspace'
import Portfolios from './Portfolios'
import { LoanPage } from './Loans'
import Compare from './Compare'
import Quality from './Quality'
import Backtests from './Backtests'
import { SessionGate } from './SessionGate'

const client = new QueryClient({
  defaultOptions: { queries: { staleTime: Infinity, retry: false } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <SessionGate>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/map" element={<Dashboard largeMap />} />
            <Route path="/simulate" element={<ExperimentWorkspace page="simulate" />} />
            <Route path="/experiments" element={<ExperimentWorkspace page="list" />} />
            <Route path="/backtests" element={<Backtests />} />
            <Route path="/experiments/:runId" element={<ExperimentWorkspace page="detail" />} />
            <Route path="/runs/:runId/portfolios/:portfolioId?" element={<Portfolios />} />
            <Route path="/runs/:runId/loans/:loanId" element={<LoanPage />} />
            <Route path="/runs/:runId/compare" element={<Compare />} />
            <Route path="/runs/:runId/disagreements" element={<Compare showDisagreements />} />
            <Route path="/runs/:runId/quality" element={<Quality />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </SessionGate>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
