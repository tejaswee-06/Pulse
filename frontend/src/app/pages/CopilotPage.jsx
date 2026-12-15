import Assistant from '../assistant/Assistant'
import { Greeting } from '../ui/bits'

/**
 * Full-screen view of the SAME assistant that floats on every page (same conversation, same voice).
 * Not a separate chatbot: CFO, CMO and Operations are modes of this one assistant.
 */
export default function CopilotPage() {
  return (
    <div className="pa-page">
      <Greeting kicker="Ask PULSE" lede="Ask about sales, customers, payments, campaigns, stock or money — in English or Hindi."
        small="Answers come from your own verified records. PULSE can prepare drafts; nothing starts without your approval.">
        {(n) => <>How can I help, {n}?</>}
      </Greeting>
      <Assistant mode="page" />
    </div>
  )
}
