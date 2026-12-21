variable "separate_catalogs" {
  description = "Use grid_dev and grid_prod, created by hand. Set false to share one existing catalog."
  type        = bool
  default     = true
}

variable "existing_catalog" {
  description = "Catalog to use when separate_catalogs is false. Schemas get dev_ and prod_ prefixes."
  type        = string
  default     = "workspace"
}
