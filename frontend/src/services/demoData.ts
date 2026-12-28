import type { ConversationThread, Message } from '../types'

export const demoConversations: ConversationThread[] = [
  {
    id: 'amma',
    name: 'Amma',
    initials: 'A',
    preferredLanguage: 'hi-IN',
    preview: 'A voice note about homemade kheer',
    previewKey: 'conversation.ammaPreview',
    kind: 'direct',
  },
  {
    id: 'family-circle',
    name: 'Family circle',
    initials: 'FC',
    preferredLanguage: 'en-IN',
    preview: 'Sunday plans and a few photos',
    nameKey: 'conversation.familyCircle',
    previewKey: 'conversation.familyPreview',
    kind: 'family',
  },
]

export const demoMessages: Message[] = [
  {
    id: 'amma-morning',
    conversationId: 'amma',
    sender: 'Amma',
    initials: 'A',
    createdAt: '2026-12-28T09:41:00+05:30',
    languageCode: 'hi-IN',
    text: 'सुप्रभात बेटा! आज यहाँ बहुत अच्छी धूप निकली है। तुम्हारा दिन कैसा जा रहा है?',
    sent: false,
  },
  {
    id: 'riya-reply',
    conversationId: 'amma',
    sender: 'Riya Sharma',
    initials: 'R',
    createdAt: '2026-12-28T09:48:00+05:30',
    languageCode: 'en-IN',
    text: 'Good morning, Amma! It’s lovely to hear from you. I’ll call you after work today ❤️',
    sent: true,
  },
  {
    id: 'family-plans',
    conversationId: 'family-circle',
    sender: 'Amma',
    initials: 'A',
    createdAt: '2026-12-27T18:20:00+05:30',
    languageCode: 'hi-IN',
    text: 'रविवार को सब लोग घर आ रहे हैं न? मैं सबके लिए खाना बनाऊँगी।',
    sent: false,
  },
  {
    id: 'family-answer',
    conversationId: 'family-circle',
    sender: 'Riya Sharma',
    initials: 'R',
    createdAt: '2026-12-27T18:27:00+05:30',
    languageCode: 'en-IN',
    text: 'Yes, I’ll be there! I can bring dessert for everyone.',
    sent: true,
  },
]
