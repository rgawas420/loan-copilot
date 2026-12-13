import { businessLoanLong } from "./businessLoanPage.js";
import { homeLoanLong } from "./homeLoanPage.js";
import { lapLoanLong } from "./lapLoanPage.js";
import { carLoanLong, educationLoanLong, goldLoanLong, loanAgainstCarLong, microLoanLong, twoWheelerLoanLong } from "./otherLoanPages.js";
import { personalLoanLong } from "./personalLoanPage.js";

// Every loan type with a long-form page (LongLoanPage.jsx), by path. Marketplace.jsx routes these paths to it, and
// seo.js takes their titles, descriptions, breadcrumbs and FAQs from here. Plain JS, so Node can load it.
export const longLoanPages = {
  "/marketplace/personal-loan": personalLoanLong,
  "/marketplace/business-loan": businessLoanLong,
  "/marketplace/home-loan": homeLoanLong,
  "/marketplace/loan-against-property": lapLoanLong,
  "/marketplace/loans/car-loan": carLoanLong,
  "/marketplace/loans/two-wheeler-loan": twoWheelerLoanLong,
  "/marketplace/loans/gold-loan": goldLoanLong,
  "/marketplace/loans/education-loan": educationLoanLong,
  "/marketplace/loans/loan-against-car": loanAgainstCarLong,
  "/marketplace/loans/micro-loan": microLoanLong,
};
