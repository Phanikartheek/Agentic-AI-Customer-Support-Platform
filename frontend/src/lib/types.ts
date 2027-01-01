export type UserRole = "customer" | "agent" | "admin";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

export interface ConversationSummary {
  id: string;
  status: string;
  started_at: string;
  last_message_at: string;
  expires_at: string;
}

export interface Citation {
  document_id?: string;
  title: string;
  doc_type: string;
  version: number;
  chunk_index?: number;
  score: number;
  excerpt?: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  sender_type: string;
  content: string;
  citations?: Citation[] | null;
  feedback_rating?: number | null;
  created_at: string;
}

export interface OrderSummary {
  order_number: string;
  status: string;
  carrier: string | null;
  tracking_number: string | null;
  ordered_at: string;
  estimated_delivery_at: string | null;
  delivered_at: string | null;
}

export interface OrderItemView {
  order_item_id: string;
  name: string;
  quantity: number;
  category: string;
}

export interface OrderDetail extends OrderSummary {
  items: OrderItemView[];
}

export interface ReturnCheckResult {
  order_number: string;
  category: string;
  window_days: number;
  days_since_delivery: number | null;
  eligible: boolean;
  requires_human_review: boolean;
  reason: string;
}

export interface RefundDetail {
  refund_number: string;
  status: string;
  amount: string;
  approved_at: string | null;
  expected_settlement_at: string | null;
  eta_from: string | null;
  eta_to: string | null;
}

export interface TicketMessageItem {
  id: string;
  content: string;
  sender_role: string;
  created_at: string;
}

export interface TicketSummary {
  ticket_id: string;
  ticket_number: string;
  category: string;
  status: string;
  priority: string;
  created_at: string;
  resolved_at: string | null;
}

export interface TicketDetail extends TicketSummary {
  ai_summary?: string;
  replies: TicketMessageItem[];
}
