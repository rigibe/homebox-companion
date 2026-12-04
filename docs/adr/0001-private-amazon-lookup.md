# Run Amazon lookup as a private service

Amazon listing extraction changes independently of Companion and requires outbound access to storefronts. We run a pinned Omkar Cloud scraper behind a product-only interface with restricted egress, rather than bundling the full scraper in Companion or sending lookups to a hosted API. This adds a service to operate but lets us update or disable extraction independently and keeps Homebox credentials out of the scraper.
