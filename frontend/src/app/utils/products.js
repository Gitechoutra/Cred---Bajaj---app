/** Loan and EMI types for the "Add a loan / EMI" form. */

// EMI emojis never repeat a loan emoji, so "Two-Wheeler Loan" and "Two-Wheeler Loan EMI" look different.
export const LOAN_TYPES = [
  { key: "personal", name: "Personal Loan", emoji: "💰" },
  { key: "home", name: "Home Loan", emoji: "🏠" },
  { key: "business", name: "Business Loan", emoji: "💼" },
  { key: "gold", name: "Gold Loan", emoji: "🪙" },
  { key: "durable", name: "Consumer Durable Loan", emoji: "📺" },
  { key: "two_wheeler", name: "Two-Wheeler Loan", emoji: "🏍️" },
  { key: "car", name: "Car Loan", emoji: "🚗" },
  { key: "lap", name: "Loan Against Property", emoji: "🏢" },
  { key: "education", name: "Education Loan", emoji: "🎓" },
  { key: "las", name: "Loan Against Securities", emoji: "📈" },
];

export const EMI_TYPES = [
  { key: "mobile", name: "Mobile Phone EMI", emoji: "📱" },
  { key: "electronics", name: "Consumer Electronics EMI", emoji: "🎧" },
  { key: "appliances", name: "Home Appliances EMI", emoji: "🧺" },
  { key: "laptop", name: "Laptop & Computer EMI", emoji: "💻" },
  { key: "personal", name: "Personal Loan EMI", emoji: "💸" },
  { key: "two_wheeler", name: "Two-Wheeler Loan EMI", emoji: "🛵" },
  { key: "furniture", name: "Furniture EMI", emoji: "🛋️" },
  { key: "home", name: "Home Loan EMI", emoji: "🔑" },
  { key: "car", name: "Car Loan EMI", emoji: "🚙" },
  { key: "education", name: "Education Loan EMI", emoji: "📚" },
];
